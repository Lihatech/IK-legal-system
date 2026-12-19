import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';
import PdfEvidencePanel from './PdfEvidencePanel';
import './BenchmarkWorkspace.css';

const types = { retrieval: 'Retrieval quality', generation: 'Generation quality', performance: 'Performance', acquisition: 'Document acquisition', workflow: 'Workflow quality' };
const grades = ['Irrelevant', 'Marginal', 'Relevant', 'Highly relevant'];
const steps = ['Select saved work', 'Review evidence', 'Resolve differences (optional)', 'Freeze & evaluate'];
const percent = (value, id) => value == null ? 'Unavailable' : id.endsWith('_ms') ? `${value.toFixed(1)} ms` : `${(value * 100).toFixed(1)}%`;
const metricHelp = {
  precision_at_5: 'Share of the top five results that reviewers marked relevant.',
  recall_at_5: 'Share of all known relevant evidence found in the top five.',
  f1_at_5: 'Combined balance of precision and recall.',
  hit_rate_at_5: 'Questions with at least one relevant result in the top five.',
  mrr_at_5: 'How early the first relevant result appeared.',
  map_at_5: 'How consistently relevant results appeared near the top.',
  ndcg_at_5: 'Ranking quality using the reviewers’ 0–3 relevance grades.',
  retrieval_success_rate: 'Share of attempted document downloads that completed successfully.',
  document_coverage: 'Share of the expected documents in this batch that were acquired.',
  duplicate_rate: 'Share of acquired documents that were already cached; lower is better for a fresh batch.',
  parsing_success: 'Share of completed PDF text-extraction attempts that succeeded.',
  metadata_completeness: 'Share of required ID, title, court and date fields that were populated.',
};
const metricOrder = ['precision_at_5', 'recall_at_5', 'f1_at_5', 'hit_rate_at_5', 'mrr_at_5', 'map_at_5', 'ndcg_at_5'];
const scoreState = (value, id) => {
  if (value == null) return ['Unavailable', 'neutral'];
  if (id.endsWith('_ms')) return ['Recorded', 'neutral'];
  if (id === 'duplicate_rate') return value === 0 ? ['No duplicates', 'strong'] : [`${Math.round(value * 100)}% cached`, 'neutral'];
  if (value >= 0.85) return ['High', 'strong'];
  if (value >= 0.6) return ['Medium', 'moderate'];
  return ['Low', 'attention'];
};
const runSummary = (scores) => {
  if (scores.retrieval_success_rate === 1 && scores.document_coverage === 1 && scores.parsing_success === 1 && scores.metadata_completeness === 1 && scores.duplicate_rate === 0) return 'All expected documents were downloaded, parsed and recorded with complete metadata. No cached duplicates were used.';
  if (scores.duplicate_rate > 0 && scores.retrieval_success_rate === 1) return 'The acquisition completed successfully and reused documents already present in the local cache.';
  if (scores.hit_rate_at_5 === 1 && scores.mrr_at_5 === 1 && scores.precision_at_5 < 0.5) return 'A relevant result appeared first for every question, but the remaining top-five results contained considerable noise.';
  if (scores.ndcg_at_5 >= 0.8) return 'The retriever ranked the reviewed evidence well overall.';
  if (scores.recall_at_5 < 0.6) return 'The retriever missed a substantial part of the known relevant evidence.';
  return 'Use the metric explanations below to identify the strongest improvement opportunity.';
};
async function request(path, body, signal) {
  const response = await fetch(`${EVAL_API}/benchmarks${path}`, { method: body ? 'POST' : 'GET', headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined, signal: signal || AbortSignal.timeout(30000) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the highlighted inputs and try again.');
  return data;
}

async function workspace(module) {
  const response = await fetch(`${EVAL_API}/sync/${module}`, { method: 'POST', signal: AbortSignal.timeout(30000) });
  if (!response.ok && response.status !== 409) throw new Error('Could not load saved module work. Check the evaluation service and retry.');
  return Promise.all([request(`?module=${module}`), request(`/saved/${module}`)]);
}

const workflowStatusLabel = (status) => ({ awaiting_review: 'Pending review', approved: 'Approved', rejected: 'Rejected', blocked: 'Blocked' }[status] || status || 'Not recorded');
const sourceRouteLabel = (origin) => ({ qa_vector_db: 'Knowledge base', research_vector_db: 'Knowledge base', vector_db: 'Knowledge base', indian_kanoon: 'Indian Kanoon', web: 'Official web', uploaded_pdf: 'Attached PDF' }[origin] || String(origin || 'No source').replaceAll('_', ' '));

function SavedOutputOption({ sample, selected, included, unavailable, disabled, onChange, agentic }) {
  const ineligible = agentic && sample.benchmark_eligible === false;
  const reason = included ? 'Already included' : unavailable ? 'Ranking was not recorded; sync or run a new search.' : ineligible ? sample.eligibility_reason : '';
  return <label className={`bw-output ${selected ? 'is-selected' : ''} ${ineligible ? 'is-ineligible' : ''}`}>
    <input type="checkbox" checked={selected || Boolean(included)} disabled={disabled || unavailable || included || ineligible} onChange={onChange} />
    <span className="bw-output-content">
      <strong>{sample.question || sample.id}</strong>
      {agentic && <span className="bw-output-tags"><em className={`is-${sample.workflow_status || 'unknown'}`}>{workflowStatusLabel(sample.workflow_status)}</em><em>{sourceRouteLabel(sample.source_origin)}</em></span>}
      {agentic && sample.source_name && <small><b>Selected source:</b> {sample.source_name}</small>}
      <small>{reason || (agentic ? `${sample.captured_at ? new Date(sample.captured_at).toLocaleString() : 'Date not recorded'} · Run ${sample.id.slice(0, 12)}` : `Saved output · ${sample.id.slice(0, 12)}`)}</small>
      {agentic && sample.source_url && <small className="bw-output-url">{sample.source_url}</small>}
    </span>
  </label>;
}

function ReviewForm({ benchmark, query, reviewer, save, busy, module }) {
  const own = Object.values(query.reviews)[0];
  const [values, setValues] = useState(own?.grades || {});
  const [reference, setReference] = useState(own?.reference || '');
  const [note, setNote] = useState(own?.note || '');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const retrieval = benchmark.kind === 'retrieval';
  const candidates = query.candidates.filter((candidate) => `${candidate.source} ${candidate.text}`.toLowerCase().includes(search.toLowerCase()));
  const missing = query.candidates.filter((candidate) => values[candidate.id] == null).length;
  return <div className="bw-review">
    <div className="bw-tip"><strong>Your independent review</strong><p>Other reviewers’ grades and the original result order are hidden here. Save a draft at any time. Submit only after checking the source evidence.</p></div>
    {query.samples[0] && <details><summary>Browse original PDF evidence</summary><PdfEvidencePanel module={module} sampleId={query.samples[0].id} allowReference={!retrieval} disabled={busy} onReference={(text) => setReference(text)} /></details>}
    {retrieval ? <>
      <div className="bw-toolbar"><label>Find a candidate<input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(0); }} placeholder="Search source or passage text" /></label><span className="bw-badge">{query.candidates.length - missing} / {query.candidates.length} graded</span></div>
      {!query.candidates.length && <p className="bw-tip">This saved search returned no candidates. Add current-index candidates before submitting reviews.</p>}
      {candidates.slice(page * 8, page * 8 + 8).map((candidate) => <article className="bw-candidate" key={candidate.id}>
        <div className="bw-candidate-heading"><strong>{candidate.source}</strong><small title={candidate.id}>ID {candidate.id.slice(0, 12)}</small></div>
        <p className="bw-passage">{candidate.text || 'No text was captured. Consult the original source before grading this ID.'}</p>
        <fieldset disabled={busy}><legend>How useful is this evidence for the question?</legend><div className="bw-grade-options">{grades.map((label, grade) => <label className={values[candidate.id] === grade ? 'is-selected' : ''} key={grade}><input type="radio" name={`grade-${candidate.id}`} checked={values[candidate.id] === grade} onChange={() => setValues((current) => ({ ...current, [candidate.id]: grade }))} /><b>{grade}</b><span>{label}</span></label>)}</div></fieldset>
      </article>)}
      <div className="bw-toolbar"><button disabled={page === 0} onClick={() => setPage(page - 1)}>Previous candidates</button><span>{candidates.length ? `${page * 8 + 1}–${Math.min(page * 8 + 8, candidates.length)} of ${candidates.length}` : 'No matching candidates'}</span><button disabled={(page + 1) * 8 >= candidates.length} onClick={() => setPage(page + 1)}>Next candidates</button></div>
    </> : <label>Source-checked reference {module === 'summary' ? 'summary' : module === 'comprehension' ? 'field value' : 'answer'}<textarea rows={9} value={reference} onChange={(event) => setReference(event.target.value)} placeholder="Write the correct reference after checking the original source." /></label>}
    <label>Evidence notes<textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Source pages, interpretation, or reasons for difficult judgments" /></label>
    <div className="bw-actions"><button disabled={busy || !reviewer.trim()} onClick={() => save({ grades: values, reference, note, submit: false })}>Save review draft</button><button className="bw-primary" disabled={busy || !reviewer.trim() || (retrieval ? missing > 0 || !query.candidates.length : !reference.trim())} onClick={() => save({ grades: values, reference, note, submit: true })}>{busy ? 'Saving…' : 'Submit independent review'}</button></div>
    {retrieval && missing > 0 && <p className="bw-help">{missing} candidates still need a grade before submission. Unjudged does not mean irrelevant.</p>}
  </div>;
}

function ResolutionForm({ query, kind, resolve, busy }) {
  const [key, setKey] = useState('');
  const [grade, setGrade] = useState('');
  const [reference, setReference] = useState('');
  const [reason, setReason] = useState('');
  const [reviewer, setReviewer] = useState('');
  const ready = query.review_status.submitted_reviews >= 1;
  const unresolved = query.review_status.unresolved;
  const chosen = key && unresolved.includes(key) ? key : unresolved[0];
  if (!ready) return <div className="bw-empty"><h3>Waiting for a completed review</h3><p>Submit one complete review for this question. If additional reviewers are used, differences can be resolved here.</p></div>;
  if (!unresolved.length) return <div className="bw-tip bw-success"><strong>This question is ready.</strong><p>All judgments agree or have a recorded resolution.</p></div>;
  const candidate = query.candidates.find((item) => item.id === chosen);
  return <div className="bw-review">
    <label>Disagreement to resolve<select value={chosen || ''} onChange={(event) => { setKey(event.target.value); setGrade(''); setReason(''); }}>{unresolved.map((id, index) => <option key={id} value={id}>{kind === 'retrieval' ? `Candidate ${index + 1} · ${id.slice(0, 12)}` : 'Reference answer'}</option>)}</select></label>
    {candidate && <article className="bw-candidate"><strong>{candidate.source}</strong><p className="bw-passage">{candidate.text}</p></article>}
    <div className="bw-review-comparison">{Object.values(query.reviews).filter((review) => review.submitted).map((review) => <article key={review.reviewer}><strong>{review.reviewer}</strong><p>{kind === 'retrieval' ? `Grade ${review.grades[chosen]} — ${grades[review.grades[chosen]]}` : review.reference}</p><small>{review.note || 'No additional notes'}</small></article>)}</div>
    <label>Person recording the final decision<input value={reviewer} onChange={(event) => setReviewer(event.target.value)} /></label>
    {kind === 'retrieval' ? <label>Final agreed grade<select value={grade} onChange={(event) => setGrade(event.target.value)}><option value="">Choose grade</option>{grades.map((label, index) => <option value={index} key={label}>{index} — {label}</option>)}</select></label> : <label>Final agreed reference<textarea rows={7} value={reference} onChange={(event) => setReference(event.target.value)} /></label>}
    <label>Reason for this decision<textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
    <button className="bw-primary" disabled={busy || !reviewer.trim() || !reason.trim() || (kind === 'retrieval' ? grade === '' : !reference.trim())} onClick={() => resolve({ candidate_id: chosen, reviewer, grade: grade === '' ? null : Number(grade), reference, note: reason })}>Save final decision</button>
  </div>;
}

export default function BenchmarkWorkspace({ module, label, catalog }) {
  const [list, setList] = useState([]);
  const [saved, setSaved] = useState([]);
  const [benchmark, setBenchmark] = useState(null);
  const [versions, setVersions] = useState([]);
  const [runs, setRuns] = useState([]);
  const [versionId, setVersionId] = useState('');
  const [versionQuestions, setVersionQuestions] = useState([]);
  const [tab, setTab] = useState(0);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState('');
  const [kind, setKind] = useState(module === 'research' || module === 'legal_qa' || module === 'agentic' ? 'retrieval' : module === 'document_retrieval' ? 'acquisition' : 'generation');
  const [selection, setSelection] = useState([]);
  const [search, setSearch] = useState('');
  const [questionId, setQuestionId] = useState('');
  const [reviewer, setReviewer] = useState('');
  const [loadedReviewer, setLoadedReviewer] = useState('');
  const [scope, setScope] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [metrics, setMetrics] = useState([]);
  const [source, setSource] = useState('frozen');
  const [choices, setChoices] = useState({});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const currentKind = benchmark?.kind || kind;
  const availableMetrics = catalog.filter((metric) => metric.category === types[currentKind] && metric.supported);
  const allMetricsSelected = availableMetrics.length > 0 && availableMetrics.every((metric) => metrics.includes(metric.id));
  const question = benchmark?.queries.find((item) => item.id === questionId) || benchmark?.queries[0];
  const frozen = benchmark?.status === 'frozen';
  const needsReview = ['retrieval', 'generation'].includes(currentKind);
  const refresh = async () => {
    const [benchmarks, outputs] = await workspace(module);
    setList(benchmarks.benchmarks); setSaved(outputs.samples);
  };
  useEffect(() => {
    let active = true;
    setLoading(true); setBenchmark(null); setCreating(false); setError(''); setSelection([]);
    workspace(module).then(([benchmarks, outputs]) => { if (active) { setList(benchmarks.benchmarks); setSaved(outputs.samples); } }).catch((failure) => { if (active) setError(failure.message); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [module]);
  useEffect(() => {
    const controller = new AbortController();
    setVersionQuestions([]); setChoices({});
    if (versionId) request(`/versions/${versionId}`, undefined, controller.signal).then((data) => setVersionQuestions(data.queries)).catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [versionId]);
  const perform = async (work) => {
    setBusy(true); setError(''); setNotice('');
    try { await work(); } catch (failure) { setError(failure.message); } finally { setBusy(false); }
  };
  const load = async (id, actor = loadedReviewer, step = tab) => {
    const [data, versionData, runData] = await Promise.all([request(`/${id}?reviewer=${encodeURIComponent(actor)}&reveal=${step === 2}`), request(`/${id}/versions`), request(`/${id}/runs`)]);
    setBenchmark(data); setVersions(versionData.versions); setRuns(runData.runs);
    setVersionId((current) => versionData.versions.some((version) => version.id === current) ? current : versionData.versions[0]?.id || '');
    return data;
  };
  const action = (type, payload = {}) => perform(async () => {
    const updated = await request(`/${benchmark.id}/actions`, { action: type, revision: benchmark.revision, ...payload });
    await load(benchmark.id); await refresh();
    setNotice(type === 'review' ? payload.submit ? 'Review submitted. Each reviewer’s grades are stored separately.' : 'Review draft saved.' : type === 'freeze' ? 'Benchmark version frozen. You can now calculate metrics.' : 'Benchmark updated.');
    if (type === 'freeze') { setTab(3); setConfirmed(false); setVersionId(updated.latest_version.id); }
  });
  const open = (id) => perform(async () => { setCreating(false); setTab(0); setQuestionId(''); setSelection([]); setChoices({}); setMetrics([]); setLoadedReviewer(''); setReviewer(''); setScope(''); setConfirmed(false); setSource('frozen'); await load(id, '', 0); });
  const chooseStep = (index) => perform(async () => { await load(benchmark.id, loadedReviewer, index); setTab(index); });
  const selectable = saved.filter((sample) => `${sample.question || ''} ${sample.workflow_status || ''} ${sample.source_origin || ''} ${sample.source_name || ''}`.toLowerCase().includes(search.toLowerCase()));
  const selectedVersion = versions.find((version) => version.id === versionId);
  return <section className="benchmark-workspace" aria-label={`${label} reviewed benchmarks`} aria-busy={busy || loading}>
    <header className="bw-header"><div><span className="bw-eyebrow">RESEARCH EVALUATION</span><h1>{label} benchmarks</h1><p>Use saved work. Review the evidence once. Compare results against a fixed benchmark.</p></div><button className="bw-primary" disabled={busy} onClick={() => { setCreating(true); setBenchmark(null); setSelection([]); setName(''); setMetrics([]); setError(''); }}>Create benchmark</button></header>
    <div className="bw-process">{['Select saved questions', 'Review & agree', 'Save a fixed version', 'Calculate & compare'].map((text, index) => <span key={text}><b>{index + 1}</b>{text}</span>)}</div>
    {error && <div className="bw-alert" role="alert">{error}<button onClick={() => perform(refresh)} disabled={busy}>Reload saved work</button></div>}
    {notice && <div className="bw-tip bw-success" role="status">{notice}</div>}
    {busy && <p className="bw-loading" role="status"><span className="module-eval-spinner" /> Saving or loading benchmark…</p>}
    <div className="bw-layout"><aside className="bw-library"><div className="bw-library-heading"><h2>Your benchmarks</h2><span>{list.length}</span></div>
      {loading ? <p role="status">Loading saved benchmarks…</p> : !list.length ? <p className="bw-help">No benchmarks yet. Create one from existing saved questions; no JSON upload is needed.</p> : list.map((item) => <button key={item.id} className={`bw-library-item ${benchmark?.id === item.id ? 'is-active' : ''}`} disabled={busy} onClick={() => open(item.id)}><strong>{item.name}</strong><span>{types[item.kind]} · {item.questions} items</span><small>{item.status === 'frozen' ? `Frozen v${item.latest_version?.number}` : `${item.ready_questions}/${item.questions} ready · Draft`}</small></button>)}
      <button disabled={busy} onClick={() => perform(async () => { const response = await fetch(`${EVAL_API}/sync/${module}`, { method: 'POST', signal: AbortSignal.timeout(30000) }); const body = await response.json(); if (!response.ok) throw new Error(body.detail || 'Sync failed.'); await refresh(); setNotice(`${body.n_samples} saved items available. Existing benchmark versions were not changed.`); })}>Sync saved module work</button>
    </aside><div className="bw-main">
      {benchmark && <><div className="bw-benchmark-title"><h2>{benchmark.name}</h2><span className="bw-badge">{frozen ? `Frozen v${benchmark.latest_version?.number}` : 'Draft · editable'}</span>{frozen && <button disabled={busy} onClick={() => action('fork')}>Create next draft version</button>}</div><nav className="bw-step-tabs" aria-label="Benchmark preparation steps">{steps.map((text, index) => <button key={text} className={tab === index ? 'is-active' : ''} aria-current={tab === index ? 'step' : undefined} disabled={busy} onClick={() => chooseStep(index)}><b>{index + 1}</b>{text}</button>)}</nav></>}
      {creating || benchmark && tab === 0 ? <section className="bw-card"><div className="bw-section-heading"><div><span className="bw-eyebrow">STEP 1</span><h2>{creating ? 'Build a benchmark from saved work' : 'Selected questions & candidate pool'}</h2></div>{benchmark && <span className="bw-badge">{benchmark.status}</span>}</div>
        {creating && <div className="bw-form-grid"><label>Benchmark name<input value={name} maxLength={160} onChange={(event) => setName(event.target.value)} placeholder="e.g. Bail retrieval pilot" /></label><label>Evaluation type<select value={kind} onChange={(event) => { setKind(event.target.value); setSelection([]); }}>{Object.entries(types).filter(([, category]) => catalog.some((metric) => metric.category === category)).map(([value, text]) => <option value={value} key={value}>{text}</option>)}</select></label></div>}
        {benchmark && <div className="bw-selected-list">{benchmark.queries.map((item) => <article key={item.id}><strong>{item.question}</strong><small>{item.samples.length} saved output(s) · {item.candidates.length} candidates</small>{currentKind === 'retrieval' && !frozen && <button disabled={busy} onClick={() => action('pool', { question_id: item.id })}>Include current-index candidates</button>}</article>)}</div>}
        {!frozen && <><label>Find saved questions<input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search question, status, route or selected source" /></label><div className="bw-output-list">{selectable.map((sample) => { const unavailable = currentKind === 'retrieval' && !sample.ranking_available; const included = benchmark?.queries.some((item) => item.samples.some((output) => String(output.id) === sample.id)); return <SavedOutputOption key={sample.id} sample={sample} selected={selection.includes(sample.id)} included={included} unavailable={unavailable} disabled={busy} agentic={module === 'agentic'} onChange={(event) => setSelection((current) => event.target.checked ? [...current, sample.id] : current.filter((id) => id !== sample.id))} />; })}{!saved.length && <p className="bw-help">No saved work found. Run the module normally, save the result, then use “Sync saved module work”.</p>}</div>
          <div className="bw-actions"><span>{selection.length} outputs selected</span><button className="bw-primary" disabled={busy || !selection.length || creating && !name.trim()} onClick={() => creating ? perform(async () => { const data = await request('', { module, name, kind, sample_ids: selection }); setCreating(false); setBenchmark(data); setQuestionId(data.queries[0]?.id || ''); setSelection([]); setTab(0); await refresh(); setNotice('Draft created from real saved outputs. Add missed candidates, then continue to independent review.'); }) : action('add_samples', { sample_ids: selection })}>{creating ? 'Create draft benchmark' : 'Add selected outputs'}</button>{benchmark && <button disabled={busy} onClick={() => chooseStep(1)}>Continue to review</button>}</div></>}
        {currentKind === 'retrieval' && <p className="bw-help">For the same question, select outputs from different retrieval methods to pool their candidates. Including the current index adds real candidates; it does not assign relevance grades.</p>}
      </section> : !benchmark ? <section className="bw-card bw-empty"><h2>Turn saved work into a trusted test set</h2><p>Select “Create benchmark” to choose questions and prepare independent reviews. Your normal module workflow and generation evaluation remain available.</p></section> : null}
      {benchmark && <>
        {[1, 2].includes(tab) && <section className="bw-card">
          <label>Question or saved task<select value={question?.id || ''} onChange={(event) => setQuestionId(event.target.value)}>{benchmark.queries.map((item, index) => <option key={item.id} value={item.id}>{index + 1}. {item.question}</option>)}</select></label>
          <h3 className="bw-question">{question?.question}</h3>
          {!needsReview ? <div className="bw-tip"><strong>These metrics use recorded execution data.</strong><p>Relevance grades and reference answers are not required. Freeze the selected records and calculate the available metrics. Workflow completion measures recorded steps, not legal task success.</p></div> : frozen ? <div className="bw-tip">This version is frozen. Its reviews are preserved. Create the next draft version to edit.</div> : tab === 1 ? <>
            <div className="bw-toolbar"><label>Your reviewer name<input value={reviewer} onChange={(event) => setReviewer(event.target.value)} placeholder="Enter your name" /></label><button disabled={busy || !reviewer.trim()} onClick={() => perform(async () => { await load(benchmark.id, reviewer, 1); setLoadedReviewer(reviewer); })}>Open my independent review</button></div>
            <p className="bw-help">Reviewer names are self-declared. Use separate people for independent review; this application does not verify identity or qualifications.</p>
            {loadedReviewer && reviewer === loadedReviewer && question && <ReviewForm key={`${benchmark.id}-${question.id}-${loadedReviewer}-${benchmark.revision}`} benchmark={benchmark} query={question} reviewer={loadedReviewer} busy={busy} module={module} save={(payload) => action('review', { ...payload, reviewer: loadedReviewer, question_id: question.id })} />}
            <p className="bw-help">{question?.reviewers.filter((actor) => actor.submitted).length || 0} completed review(s) submitted for this question. One completed review is sufficient; additional reviewers are optional.</p>
          </> : question && <ResolutionForm key={`${question.id}-${benchmark.revision}`} query={question} kind={currentKind} busy={busy} resolve={(payload) => action('resolve', { ...payload, question_id: question.id })} />}
        </section>}
        {tab === 3 && <section className="bw-card"><span className="bw-eyebrow">STEP 4</span><h2>Save a fixed version & calculate</h2>
          {!frozen ? <><ul className="bw-checklist">{benchmark.queries.map((item) => <li key={item.id}><strong>{item.question}</strong><span>{!needsReview ? 'Recorded measurements selected' : item.review_status.submitted_reviews < 1 ? 'Review not submitted' : item.review_status.unresolved.length ? `${item.review_status.unresolved.length} differences remain` : 'Review complete'}</span></li>)}</ul><label>Corpus version and evaluation scope<textarea rows={4} value={scope} onChange={(event) => setScope(event.target.value)} placeholder="Record the PDF collection/version, chunking, retrieval methods used to pool candidates, and any coverage limitations." /></label><label className="bw-check"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />I checked the selected evidence and review-pool scope. I understand pooled recall is not exhaustive corpus recall.</label><button className="bw-primary" disabled={busy || !scope.trim() || !confirmed || needsReview && benchmark.queries.some((item) => item.review_status.submitted_reviews < 1 || item.review_status.unresolved.length)} onClick={() => action('freeze', { confirmed, note: scope })}>Freeze benchmark version</button></> : <p className="bw-tip bw-success">The benchmark is frozen. Later workspace changes cannot overwrite this version’s questions, evidence or judgments.</p>}
          {!!versions.length && <>
            <div className="bw-form-grid"><label>Benchmark version<select value={versionId} onChange={(event) => setVersionId(event.target.value)}>{versions.map((version) => <option key={version.id} value={version.id}>Version {version.number} · {version.questions} questions</option>)}</select></label><label>Outputs to evaluate<select value={source} onChange={(event) => setSource(event.target.value)}><option value="frozen">Frozen saved outputs (first selected per question)</option><option value="saved">Choose another saved output per question</option></select></label></div>
            <p className="bw-help">Scores use saved outputs. No new search or model call is made. To test a new retriever, run it in the module, sync, and select its saved outputs here. Only compare runs using the same benchmark version and question set.</p>
            {source === 'saved' && <div className="bw-choice-list">{versionQuestions.map((item) => <label key={item.id}>{item.question}<select value={choices[item.id] || ''} onChange={(event) => setChoices((current) => ({ ...current, [item.id]: event.target.value }))}><option value="">Choose saved output</option>{saved.filter((sample) => sample.question.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim() === item.question.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim()).map((sample) => <option key={sample.id} value={sample.id}>{sample.id.slice(0, 14)} · {sample.configuration ? JSON.stringify(sample.configuration) : 'Configuration not recorded'}</option>)}</select></label>)}</div>}
            <fieldset><legend>Metrics to calculate</legend><div className="bw-metric-heading"><span>{metrics.length} of {availableMetrics.length} selected</span><button type="button" disabled={busy || !availableMetrics.length} onClick={() => setMetrics(allMetricsSelected ? [] : availableMetrics.map((metric) => metric.id))}>{allMetricsSelected ? 'Clear all' : 'Select all'}</button></div><div className="bw-metrics">{availableMetrics.map((metric) => <label className="bw-check" key={metric.id}><input type="checkbox" checked={metrics.includes(metric.id)} onChange={(event) => setMetrics((current) => event.target.checked ? [...new Set([...current, metric.id])] : current.filter((id) => id !== metric.id))} />{metric.label}</label>)}</div></fieldset>
            <button className="bw-primary" disabled={busy || !versionId || !metrics.length || source === 'saved' && (!versionQuestions.length || versionQuestions.some((item) => !choices[item.id]))} onClick={() => perform(async () => { await request(`/versions/${versionId}/evaluate`, { metrics, source, sample_choices: choices }); await load(benchmark.id); setNotice(`Evaluation saved for benchmark v${selectedVersion?.number}. All selected questions were included.`); })}>{busy ? 'Calculating metrics…' : 'Calculate selected metrics'}</button>
            <a className="bw-export" href={`${EVAL_API}/benchmarks/${benchmark.id}/export`} download>Export frozen benchmark versions</a>
          </>}
          {!!runs.length && <div className="bw-results">
            <div className="bw-results-title">
              <div><span className="bw-eyebrow">RESULTS</span><h3>Saved evaluations</h3></div>
              <p>Recall is measured against the known relevant items in this reviewed benchmark.</p>
            </div>
            {runs.map((run) => <article className="bw-run-result" key={run.metadata.run_id}>
              <header className="bw-run-result-header">
                <div><strong>{new Date(run.metadata.run_timestamp).toLocaleString()}</strong><span>{run.metadata.output_source === 'frozen' ? 'Frozen benchmark outputs' : 'Selected saved outputs'}</span></div>
                <dl><div><dt>Version</dt><dd>v{run.metadata.benchmark_version}</dd></div><div><dt>Questions</dt><dd>{run.metadata.n_samples}</dd></div></dl>
              </header>
              <div className="bw-run-insight"><span aria-hidden="true">i</span><div><strong>What this run says</strong><p>{runSummary(run.aggregate)}</p></div></div>
              <div className="bw-score-grid">
                {Object.entries(run.aggregate).sort(([a], [b]) => (metricOrder.indexOf(a) === -1 ? 99 : metricOrder.indexOf(a)) - (metricOrder.indexOf(b) === -1 ? 99 : metricOrder.indexOf(b))).map(([id, value]) => {
                  const metric = catalog.find((item) => item.id === id);
                  const label = metric?.label || id;
                  const [status, tone] = scoreState(value, id);
                  const isScore = !id.endsWith('_ms') && value != null;
                  const score = isScore ? Math.round(value * 100) : null;
                  return <section className={`bw-score-card is-${tone}`} key={id} aria-label={`${label}: ${percent(value, id)}. ${status}`}>
                    <div className="bw-score-card-heading"><span>{label}</span><em>{status}</em></div>
                    <strong className="bw-score-number">{percent(value, id)}</strong>
                    <p>{metricHelp[id] || metric?.requires || 'Recorded benchmark measurement.'}</p>
                    {isScore && <div className="bw-score-track" role="progressbar" aria-label={`${label} score`} aria-valuemin="0" aria-valuemax="100" aria-valuenow={score}><span style={{ width: `${score}%` }} /></div>}
                  </section>;
                })}
              </div>
              <details className="bw-run-details"><summary>Run details and recorded configurations</summary><div><p><strong>Recall scope:</strong> {run.metadata.recall_scope || 'Known relevant items in the judged pool'}</p><pre>{JSON.stringify(run.metadata.configurations, null, 2)}</pre></div></details>
            </article>)}
          </div>}
        </section>}
      </>}
    </div></div>
  </section>;
}
