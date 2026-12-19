import React from 'react';
import styles from './WorkflowProgress.module.css';

const PHASES = ['Find context', 'Generate answer', 'Human review'];
const LABELS = [
  [/plan query-first/i, 'Plan source discovery'],
  [/search vector databases/i, 'Search the knowledge base'],
  [/review context from/i, 'Review search results'],
  [/review source:/i, 'Select source context'],
  [/supported source selected:/i, 'Select supporting document'],
  [/generate ai answer/i, 'Generate AI answer'],
  [/awaiting human review|awaiting_review/i, 'Waiting for your review'],
];

function title(stage = '') {
  const primary = stage.split(';')[0];
  return LABELS.find(([pattern]) => pattern.test(primary))?.[1] || primary.replaceAll('_', ' ');
}

function phaseFor(stage = '') {
  if (/human review|awaiting.review|approved|rejected/i.test(stage)) return 2;
  if (/generate ai answer/i.test(stage)) return 1;
  return 0;
}

const SOURCE_GROUPS = [
  { key: 'knowledge', title: '1. Knowledge base', description: 'Checks the platform’s indexed vector databases first.' },
  { key: 'kanoon', title: '2. Indian Kanoon', description: 'Queries and reads Indian Kanoon directly when the knowledge base has no sufficient match.' },
  { key: 'web', title: '3. Official web fallback', description: 'Searches readable official legal websites only when earlier sources are insufficient.' },
  { key: 'answer', title: '4. Answer generation and checks', description: 'Creates the answer from the selected source and checks the original requirements.' },
  { key: 'review', title: '5. Human review', description: 'Waits for approval, rejection or a later review decision.' },
];

function groupedActivity(events) {
  const groups = Object.fromEntries(SOURCE_GROUPS.map((group) => [group.key, []]));
  let current = 'knowledge';
  events.forEach((event) => {
    const text = `${event.stage || ''} ${event.detail || ''}`;
    if (/prepare targeted|search indian kanoon|indian kanoon|context from indian_kanoon/i.test(text)) current = 'kanoon';
    else if (/official web|web sources|context from web/i.test(text)) current = 'web';
    else if (/generate ai answer|check answer|compose response/i.test(text)) current = 'answer';
    else if (/human review|awaiting.review|approved|rejected/i.test(text)) current = 'review';
    else if (/vector database|knowledge base|query-first/i.test(text)) current = 'knowledge';
    groups[current].push(event);
  });
  return SOURCE_GROUPS.map((definition) => ({ ...definition, events: groups[definition.key] })).filter((group) => group.events.length);
}

function groupOutcome(group, isLatest, overallState) {
  const combined = group.events.map((event) => `${event.stage || ''}\n${event.detail || ''}`).join('\n');
  const selected = [...group.events].reverse().map((event) => String(event.stage || '').match(/Supported source selected:\s*([^;\n]+)/i)).find(Boolean);
  const urls = [...new Set(group.events.flatMap((event) => String(event.detail || '').match(/https:\/\/[^\s]+/g) || []))];
  const succeeded = (combined.match(/Access succeeded/gi) || []).length;
  const failed = (combined.match(/Access failed/gi) || []).length;
  if (/Indian Kanoon skipped|source not permitted/i.test(combined)) return { state: 'warning', label: 'Skipped by source rule', summary: 'Indian Kanoon was not searched because this task permits only India Code or Gazette evidence.', urls, succeeded, failed };
  if (selected) return { state: 'completed', label: 'Source selected', summary: `Found and selected: ${selected[1]}`, urls, succeeded, failed };
  if (/check failed|missing as a dedicated|not a canonical/i.test(combined)) return { state: 'failed', label: 'Requirements missing', summary: 'The answer did not satisfy every requested requirement.', urls, succeeded, failed };
  if (isLatest && overallState === 'running') return { state: 'running', label: 'Checking now', summary: 'This stage is currently running.', urls, succeeded, failed };
  if (/no sufficient source found/i.test(combined)) return { state: 'warning', label: 'No suitable match', summary: group.key === 'web' ? 'No readable sufficient official source was selected.' : `No sufficient evidence was selected; the workflow continued to ${group.key === 'knowledge' ? 'Indian Kanoon' : 'official web fallback'}.`, urls, succeeded, failed };
  if (failed && !succeeded) return { state: 'failed', label: 'Access failed', summary: 'The source service was reached, but no readable page was obtained.', urls, succeeded, failed };
  if (group.key === 'review') return { state: 'waiting', label: 'Waiting for you', summary: 'The generated answer is ready for human review.', urls, succeeded, failed };
  return { state: 'completed', label: 'Stage completed', summary: group.events.at(-1)?.stage || 'Completed.', urls, succeeded, failed };
}

function Icon({ type }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
    {type === 'warning' ? <><path d="m12 3 10 18H2L12 3Z" /><path d="M12 9v5m0 3v1" /></>
      : type === 'failed' ? <path d="m6 6 12 12M6 18 18 6" />
        : type === 'waiting' ? <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>
          : type === 'running' ? <path d="M21 12a9 9 0 1 1-9-9" />
            : <path d="m5 12 4 4L19 6" />}
  </svg>;
}

export default function WorkflowProgress({ progress, loading, error, elapsedText, darkMode }) {
  const events = progress.events || [];
  const failed = Boolean(error) || ['failed', 'blocked'].includes(progress.terminal);
  const waiting = progress.terminal === 'awaiting_review';
  const rejected = progress.terminal === 'rejected';
  const state = failed ? 'failed' : waiting ? 'waiting' : rejected ? 'rejected' : loading ? 'running' : 'completed';
  const stateLabel = { failed: 'Needs attention', waiting: 'Ready for your review', rejected: 'Review rejected', running: 'In progress', completed: progress.terminal === 'approved' ? 'Approved' : 'Complete' }[state];
  const lastPhase = events.reduce((latest, event) => phaseFor(event.stage) || latest, 0);
  const currentPhase = waiting || rejected || progress.terminal === 'approved' ? 4 : lastPhase;
  const activityGroups = groupedActivity(events);
  const warning = event => event.status !== 'failed' && /unavailable|timeout|fallback|no sufficient|could not/i.test(`${event.stage} ${event.detail || ''}`);
  const warnings = events.filter(warning).length;
  const elapsed = elapsedText?.match(/(\d+)s elapsed/)?.[1];

  return <section className={`${styles.card} ${darkMode ? styles.dark : ''}`} aria-label="Workflow progress">
    <div className={styles.header}>
      <div><p className={styles.eyebrow}>LIVE ACTIVITY</p><h2>Workflow progress</h2></div>
      <span className={`${styles.badge} ${styles[state]}`} role="status" aria-live="polite"><span className={styles.dot} />{stateLabel}</span>
    </div>

    <ol className={styles.phases} aria-label="Workflow phases">
      {PHASES.map((label, index) => {
        const done = index < currentPhase || (state === 'completed' && progress.terminal === 'approved');
        return <li key={label} className={done ? styles.phaseDone : index === currentPhase ? styles.phaseActive : ''} aria-current={index === currentPhase ? 'step' : undefined}>
          <span className={styles.phaseNumber}>{done ? <Icon type="completed" /> : index + 1}</span><span>{label}</span>
        </li>;
      })}
    </ol>

    <div className={styles.current}>
      <span className={`${styles.currentIcon} ${styles[state]} ${loading && !failed ? styles.spinning : ''}`}><Icon type={waiting ? 'waiting' : failed || rejected ? 'failed' : loading ? 'running' : 'completed'} /></span>
      <div><p className={styles.eyebrow}>{waiting ? 'YOUR ACTION' : loading ? 'HAPPENING NOW' : 'LATEST UPDATE'}</p><h3>{waiting ? 'Your draft is ready for review' : title(progress.stage)}</h3>
        <p>{waiting ? 'Approve the generated answer, reject it, or leave it pending for later.' : failed ? 'Check the latest activity and error message before retrying.' : 'Each activity below records what the system has actually done.'}</p>
      </div>
    </div>

    <div className={styles.historyHeader}><h3>Retrieval and answer stages <span>{activityGroups.length}</span></h3><span>{elapsed ? `${elapsed}s elapsed` : 'Live updates'}{warnings > 0 ? ` · ${warnings} ${warnings === 1 ? 'notice' : 'notices'}` : ''}</span></div>
    <div className={styles.stageList} aria-label="Structured workflow stages">
      {activityGroups.map((group, index) => {
        const outcome = groupOutcome(group, index === activityGroups.length - 1, state);
        const uniqueEvents = group.events.filter((event, eventIndex, all) => eventIndex === all.findIndex((candidate) => candidate.stage === event.stage && candidate.detail === event.detail));
        return <article key={group.key} className={`${styles.stageCard} ${styles[`stage_${outcome.state}`]}`}>
          <div className={styles.stageHeader}><div><h4>{group.title}</h4><p>{group.description}</p></div><span className={`${styles.eventStatus} ${styles[outcome.state]}`}>{outcome.label}</span></div>
          <p className={styles.stageSummary}>{outcome.summary}</p>
          {(outcome.succeeded > 0 || outcome.failed > 0) && <p className={styles.accessCount}>{outcome.succeeded} successful access{outcome.succeeded === 1 ? '' : 'es'} · {outcome.failed} failed</p>}
          {outcome.urls.map((url) => <a key={url} href={url} target="_blank" rel="noreferrer" className={styles.sourceUrl}>{url}</a>)}
          <details className={styles.details}><summary>Technical log ({uniqueEvents.length})</summary><div className={styles.technicalLog}>{uniqueEvents.map((event, eventIndex) => <div key={`${event.time}-${eventIndex}`}><strong>{event.stage}</strong>{event.detail && <span>{event.detail}</span>}</div>)}</div></details>
        </article>;
      })}
    </div>
    {!events.length && <p className={styles.empty}>Connecting to the service. Activities will appear here as they happen.</p>}
    <div className={styles.next}><span>NEXT</span><p>{error ? 'Check the error and retry' : progress.next || 'Generate the answer'}</p></div>
  </section>;
}
