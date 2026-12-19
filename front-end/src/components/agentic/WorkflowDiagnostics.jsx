import React from 'react';
import shared from './WorkflowProgress.module.css';
import styles from './WorkflowDiagnostics.module.css';

const agentLabel = name => ({ judgment_summarization_agent: 'Summarization', legal_qa_agent: 'Question answering', reference_agent: 'References', case_processing_agent: 'Case analysis', document_assistant: 'Document assistant' }[name] || name?.replaceAll('_', ' '));
const passageCount = items => `${items?.length || 0} ${items?.length === 1 ? 'passage' : 'passages'}`;

function Evidence({ items = [] }) {
  if (!items.length) return <p className={styles.muted}>No source passages were recorded for this claim.</p>;
  return <div className={styles.excerpts}>{items.map((item, index) => <blockquote key={`${item.passage_id}-${index}`}>
    <div className={styles.sourceLabel}>{item.label || `Source page ${item.page ?? '?'}`} {item.passage_id && <code>{item.passage_id}</code>}</div>
    <p>{item.quote || 'No readable quotation was attached.'}</p>
  </blockquote>)}</div>;
}

export default function WorkflowDiagnostics({ diagnostics, darkMode }) {
  if (!diagnostics || !Object.keys(diagnostics).length) return null;
  const claims = diagnostics.claims || [];
  const repairs = diagnostics.repairs || [];
  const protocols = diagnostics.reference_protocols || [];
  return <section className={`${shared.card} ${darkMode ? shared.dark : ''} ${styles.panel}`} aria-label="Blocked run diagnostics">
    <div className={shared.header}><div><p className={shared.eyebrow}>VERIFICATION DETAILS</p><h2>Why this run stopped</h2></div><span className={`${shared.badge} ${shared.failed}`}>Review needed</span></div>
    <p className={styles.summary}>{diagnostics.summary}</p>
    <dl className={styles.facts}>
      <div><dt>Source</dt><dd>{diagnostics.source?.filename || 'No source selected'}</dd></div>
      <div><dt>Analysis attempts</dt><dd>{diagnostics.attempts_used ?? 'Not recorded'}</dd></div>
      <div><dt>Repair recorded</dt><dd>{diagnostics.repair_attempted ? 'Yes' : 'No'}</dd></div>
    </dl>
    {/^https:\/\//i.test(diagnostics.source?.url || '') && <a className={styles.link} href={diagnostics.source.url} target="_blank" rel="noopener noreferrer">Open the source document</a>}

    {claims.map(claim => <article className={styles.claim} key={claim.id}>
      <div className={styles.claimHeading}><h3>{agentLabel(claim.agent)} · Claim {claim.number}</h3><span>{claim.reported_grade === 'contradicted' ? 'Flagged as contradicted' : claim.reported_grade === 'insufficient' ? 'Insufficient support' : 'Validation failed'}</span></div>
      <p className={styles.caption}>CLAIM CHECKED</p><p className={styles.claimText}>{claim.text}</p>
      <div className={styles.reason}><p className={styles.caption}>VERIFIER’S REASON</p><p>{claim.reason || 'An individual reason was not recorded. See the validation messages below.'}</p></div>
      <details className={styles.details}><summary>Evidence checked ({passageCount(claim.evidence)})</summary><Evidence items={claim.evidence} /></details>
      <p className={styles.check}>Check: {claim.check || 'Evidence verification'}</p>
    </article>)}

    {protocols.length > 0 && <div className={styles.repairHeader}><h3>Source-reference correction</h3><p>Reference formatting is checked separately from whether a claim is supported.</p>
      {protocols.map((record, index) => <details className={styles.repair} key={`${record.id}-${index}`}>
        <summary>{agentLabel(record.agent)} · {record.id}<span>{record.outcome === 'corrected' ? 'References corrected' : 'Correction failed'}</span></summary>
        <div className={styles.repairBody}><p>{record.reason}</p>
          <h4>Claim text held fixed during reference correction</h4><p>{record.claim_text || 'Not recorded'}</p>
          <h4>References originally supplied</h4><pre className={styles.referenceData}>{JSON.stringify(record.original_references ?? 'Not recorded', null, 2)}</pre>
          <h4>IDs returned during correction</h4><pre className={styles.referenceData}>{JSON.stringify(record.returned_passage_ids ?? 'No valid reference list returned', null, 2)}</pre>
          <details className={styles.details}><summary>Allowed passage IDs</summary><pre className={styles.referenceData}>{(record.allowed_passage_ids || []).join(', ')}</pre></details>
        </div>
      </details>)}
    </div>}
    <div className={styles.repairHeader}><h3>What happened during claim repair</h3><p>{diagnostics.repair_status}</p></div>
    {repairs.map((repair, index) => <details className={styles.repair} key={`${repair.id}-${index}`}>
      <summary>{agentLabel(repair.agent)} · {repair.id?.split(':').at(-1) != null ? `Claim ${Number(repair.id.split(':').at(-1)) + 1}` : 'Claim repair'}<span>{({ revised: 'Revised', unchanged: 'Text unchanged', omitted: 'No accepted replacement' })[repair.outcome] || 'Outcome not recorded'}</span></summary>
      <div className={styles.repairBody}>
        <p className={styles.caption}>REASON SENT TO THE REPAIR AGENT</p><p>{repair.verifier_reason || 'Not recorded.'}</p>
        <div className={styles.comparison}><div><h4>Before repair</h4><p>{repair.original_claim?.text || 'Original claim not recorded.'}</p></div><div><h4>After repair</h4><p>{repair.repaired_claim?.text || 'No supported replacement was accepted.'}</p></div></div>
        {(repair.notes || []).map((note, i) => <p className={styles.note} key={i}>{note}</p>)}
        <details className={styles.details}><summary>Evidence attached after repair ({passageCount(repair.repaired_evidence)})</summary><Evidence items={repair.repaired_evidence} /></details>
        <details className={styles.details}><summary>Candidate evidence supplied for repair ({passageCount(repair.candidate_evidence)})</summary><p className={styles.muted}>These passages were available to the repair agent. Being a candidate does not mean a passage supports the claim.</p><Evidence items={repair.candidate_evidence} /></details>
      </div>
    </details>)}
    {diagnostics.repair_attempted && !repairs.length && <p className={styles.muted}>A repair step was recorded, but claim-level before/after details were not saved for this run.</p>}
    <details className={styles.details}><summary>Technical validation messages ({diagnostics.errors?.length || 0})</summary><ul>{(diagnostics.errors || []).map((error, index) => <li key={index}>{error}</li>)}</ul></details>
  </section>;
}
