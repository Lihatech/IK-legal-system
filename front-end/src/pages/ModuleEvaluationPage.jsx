import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import Header from '../components/dashboard/Header';
import ModuleBackButton from '../components/dashboard/ModuleBackButton';
import ModuleWorkspaceTabs from '../components/evaluation/ModuleWorkspaceTabs';
import { EVAL_API } from '../config/api';
import { EVALUATION_MODULES } from '../config/evaluationModules';
import './ModuleEvaluationPage.css';

const format = (metric) => {
  if (metric.value == null) return metric.pending_samples ? 'Calculating…' : 'Not recorded';
  if (metric.unit === 'ratio') return `${(metric.value * 100).toFixed(1)}%`;
  if (metric.unit === 'ms') return `${metric.value.toFixed(1)} ms`;
  if (metric.unit === 'qps') return `${metric.value.toFixed(2)} QPS`;
  return metric.value.toFixed(3);
};

const rowMetric = (question, metric) => ({ ...metric,
  value: question.metrics?.[metric.id],
  pending_samples: question.pending_metrics?.includes(metric.id)
    || (metric.id === 'context_recall' && question.context_coverage?.pending)
    || (['recall_at_5','f1_at_5'].includes(metric.id) && question.corpus?.pending)
    || (question.status === 'pending' && ['precision_at_5','hit_rate_at_5','dcg_at_5','ndcg_at_5','context_precision'].includes(metric.id)) ? 1 : 0,
});

function MetricValue({ metric }) {
  return metric.value == null && metric.pending_samples
    ? <span className="evaluation-calculating" role="status"><span className="module-eval-spinner" aria-hidden="true" /> Calculating…</span>
    : format(metric);
}

const tone = (metric) => {
  if (metric.value == null) return 'empty';
  if (metric.unit !== 'ratio') return 'neutral';
  if (metric.direction === 'neutral') return 'neutral';
  if (metric.direction === 'lower') return metric.value <= .2 ? 'high' : metric.value <= .5 ? 'medium' : 'low';
  if (metric.value >= 0.8) return 'high';
  if (metric.value >= 0.5) return 'medium';
  return 'low';
};

const metricDetails = {
  precision_at_5: ['For each run, count up to five returned chunks (R), divide by K=5, then average the run scores.', 'A run returning 3 chunks gives 3 / 5 = 60%.'],
  recall_at_5: ['For each run, divide the number of internally used chunks (U) by the returned chunks (R), then average.', 'If 2 of 3 returned chunks are recorded as used, Recall@5 is 2 / 3 = 66.7%.'],
  f1_at_5: ['Calculate operational Precision and Recall per run, combine them with the harmonic mean, then average.', 'With Precision 60% and Recall 66.7%, F1 is approximately 63.2%.'],
  hit_rate_at_5: ['Mark a run as 1 when it returned at least one chunk and 0 otherwise, then average all run flags.', 'Eight non-empty runs out of ten produce an 80% Hit Rate@5.'],
  dcg_at_5: ['Give an internally used chunk gain 1 and an unused chunk gain 0. Discount gain at lower ranks logarithmically.', 'A used chunk at rank 1 contributes more than a used chunk at rank 5.'],
  ndcg_at_5: ['Divide operational DCG by the ideal DCG for five internally used chunks.', 'The result shows returned/used rank coverage relative to the platform’s ideal five-position list.'],
  context_precision: ['Divide internally used chunks (U) by returned chunks (R) for each run, then average.', 'If the answer uses 2 of 5 returned chunks, Context Precision is 40%.'],
  context_recall: ['Divide internally used chunks (U) by K=5 for each run, then average.', 'If the answer uses 2 chunks, Context Recall is 2 / 5 = 40%.'],
  retrieval_latency: ['Add all recorded retrieval durations and divide by the number of timed runs.', 'Only runs with a valid recorded duration contribute to this score.'],
  retrieval_throughput: ['Divide the number of timed retrieval runs by their combined retrieval time in seconds.', 'Five runs taking one second in total produce 5 QPS.'],
};

export default function ModuleEvaluationPage() {
  const { moduleId } = useParams();
  const config = EVALUATION_MODULES[moduleId];
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem('darkMode') === 'true');
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [selectedMetric, setSelectedMetric] = useState(null);
  const [threshold, setThreshold] = useState(0.5);
  const mode = report?.mode || 'retrieval';
  const isRetrieval = mode === 'retrieval';

  const load = useCallback(async (signal) => {
    if (!config) return;
    const response = await fetch(`${EVAL_API}/operational/${config.source}?threshold=${threshold}`, { signal: signal || AbortSignal.timeout(10000) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || 'Could not load operational evaluation.');
    if (!signal?.aborted) setReport(body);
  }, [config, threshold]);

  useEffect(() => {
    let active = true;
    let timer;
    let request;
    setLoading(true); setError(''); setNotice(''); setReport(null);
    const poll = async () => {
      request = new AbortController();
      const timeout = setTimeout(() => request.abort(), 10000);
      try { await load(request.signal); if (active) setError(''); }
      catch (failure) { if (active) setError(failure.message); }
      finally { clearTimeout(timeout); if (active) { setLoading(false); timer = setTimeout(poll, 4000); } }
    };
    poll();
    return () => { active = false; clearTimeout(timer); request?.abort(); };
  }, [load]);

  useEffect(() => {
    if (!selectedMetric) return undefined;
    const close = (event) => { if (event.key === 'Escape') setSelectedMetric(null); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [selectedMetric]);

  const refresh = async () => {
    setRefreshing(true); setError(''); setNotice('');
    try {
      await load();
    } catch (failure) { setError(failure.message); setNotice(''); }
    finally { setRefreshing(false); }
  };

  const groups = useMemo(() => {
    const metrics = report?.metrics || [];
    return {
      retrieval: metrics.filter((metric) => metric.category !== 'workflow' && !['retrieval_latency', 'retrieval_throughput'].includes(metric.id)),
      workflow: metrics.filter((metric) => metric.category === 'workflow'),
      performance: metrics.filter((metric) => ['retrieval_latency', 'retrieval_throughput'].includes(metric.id)),
    };
  }, [report]);

  const toggleDarkMode = () => setDarkMode((current) => {
    localStorage.setItem('darkMode', String(!current));
    return !current;
  });

  if (!config) return <div className="module-eval-page"><Header darkMode={false} hideTheme /><main className="module-eval-empty"><h1>Evaluation module not found</h1><Link to="/modules">Return to modules</Link></main></div>;

  return <div className={`module-eval-page operational-eval ${darkMode ? 'is-dark bg-slate-900' : ''}`}>
    <Header darkMode={darkMode} toggleDarkMode={toggleDarkMode} badge="Evaluation" />
    <main className="module-eval-main">
      <ModuleBackButton />
      <ModuleWorkspaceTabs moduleId={moduleId} active="evaluation" />

      <section className="module-eval-heading operational-hero">
        <div><span>AUTOMATIC {isRetrieval ? 'RETRIEVAL' : mode.toUpperCase()} EVALUATION</span><h1>{config.label} Evaluation</h1><p>{isRetrieval ? 'Top-five retrieval relevance and reference-statement coverage are estimated using cosine similarity.' : mode === 'acquisition' ? 'Measures recorded downloads, parsing, indexing and metadata outcomes.' : mode === 'extraction' ? 'Automatically compares extracted statements with saved PDF/source passages and reports field presence.' : 'Automatically compares summary statements with saved PDF/source passages. No reference summary or human review is required.'}</p></div>
        <div className="operational-hero-actions"><div className="module-eval-last-run"><span>Captured evaluation records</span><strong>{report?.samples || 0} {isRetrieval ? 'retrieval run(s)' : 'saved records'}</strong><small>{report?.total_records || 0} total module records</small></div><button className="operational-refresh" disabled={refreshing} onClick={refresh}>{refreshing ? <><span className="module-eval-spinner" /> Loading…</> : 'Refresh evaluation'}</button></div>
      </section>

      {error && <div className="module-eval-notice is-error" role="alert">{error}</div>}
      {notice && <div className="module-eval-notice is-done" role="status">{notice}</div>}
      {report?.background && <div className={`module-eval-notice ${report.background.phase === 'error' ? 'is-error' : 'is-done'}`} role="status"><strong>{report.background.phase === 'error' ? 'Needs attention' : report.pending_samples ? 'Processing automatically' : 'Automatic evaluation active'}</strong><p>{report.scored_samples} scored · {report.pending_samples || 0} pending · {report.unavailable_samples || 0} unavailable (excluded from retrieval averages) · {report.total_records} saved records. {report.background.message}</p>{report.background.question && <small>{report.background.question}</small>}</div>}

      {isRetrieval ? <section className="operational-method" aria-label="Evaluation method">
        <div><strong>How this evaluation works</strong><p>Scores are calculated per question, then averaged. Recall compares relevant retrieved passages with all passages above the same cosine threshold in the complete local collection. The threshold requires calibration for research use.</p><label>Relevance threshold <select value={threshold} onChange={(event) => setThreshold(Number(event.target.value))}>{[0.3,0.4,0.5,0.6,0.7,0.8,0.9].map(value => <option key={value} value={value}>{value.toFixed(2)}</option>)}</select></label><p>Embedding model: {report?.embedding_model || 'all-mpnet-base-v2'} · {report?.scored_samples || 0} questions scored</p><p>{report?.collection?.name ? `${report.collection.name}: ${report.collection.size} unique passages · ${report.recall_pending_samples || 0} questions awaiting collection scoring` : 'No complete local collection is available for this module.'}</p>{report?.collection?.version && <small>Current collection snapshot: {report.collection.version.slice(0, 16)}</small>}</div>
        <dl><div><dt>K value</dt><dd>{report?.k || 5}</dd></div><div><dt>Human review</dt><dd>Not required</dd></div><div><dt>Model judge</dt><dd>Not used</dd></div></dl>
      </section> : <section className="operational-method"><div><strong>How this evaluation works</strong><p>{report?.method}</p><p>{mode === 'acquisition' ? 'Missing historical counters remain unavailable. Cached files are recorded outcomes, not automatically failures.' : 'Source alignment and coverage use cosine similarity with the saved original source. These estimates do not verify factual correctness; summaries intentionally omit details.'}</p>{mode !== 'acquisition' && <label>Source similarity threshold <select value={threshold} onChange={event => setThreshold(Number(event.target.value))}>{[.3,.4,.5,.6,.7,.8,.9].map(value => <option key={value} value={value}>{value.toFixed(2)}</option>)}</select></label>}</div></section>}

      {loading ? <section className="module-eval-panel module-eval-loading"><span className="module-eval-spinner" /><p>Loading recorded operational metrics…</p></section> : <>
        {report?.error && <div className="module-eval-notice is-error" role="alert">{report.error}</div>}
        <MetricSection title={isRetrieval ? 'Retrieval and context metrics' : mode === 'acquisition' ? 'Acquisition metrics' : 'Output quality metrics'} subtitle="Overall scores average available per-record scores. Missing inputs are excluded." metrics={groups.retrieval} onOpen={setSelectedMetric} />
        {groups.workflow.length > 0 && <MetricSection title="Workflow execution metrics" subtitle="Recorded operational outcomes. These scores do not establish legal task success or factual correctness." metrics={groups.workflow} onOpen={setSelectedMetric} />}
        {report?.retrieval_unit === 'candidate_document' && <section className="module-eval-panel"><p>Agentic retrieval is evaluated per selected search route using actual candidate document text. Rank is candidate-document order, not original vector chunk order. Source titles and URLs alone are excluded. {report.method}</p></section>}
        <QuestionResults key={moduleId} questions={report?.questions || []} metrics={[...groups.retrieval, ...groups.workflow]} threshold={report?.threshold ?? threshold} mode={mode} module={config.source} />
        {groups.performance.length > 0 && <MetricSection title="Performance metrics" subtitle="Calculated only when the module recorded retrieval timing." metrics={groups.performance} onOpen={setSelectedMetric} />}
        {!report?.samples && <section className="module-eval-panel operational-empty"><h2>Waiting for saved retrieval records</h2><p>Existing records are imported automatically. New module activity is picked up in the background and results appear here automatically.</p></section>}
      </>}
    </main>
    {selectedMetric && <MetricModal metric={selectedMetric} report={report} onClose={() => setSelectedMetric(null)} />}
  </div>;
}

const resultTime = (value) => {
  if (typeof value === 'number' && Number.isFinite(value)) return value < 1e12 ? value * 1000 : value;
  if (typeof value !== 'string' || !value.trim()) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
};

function QuestionResults({ questions, metrics, threshold, mode = 'retrieval', module }) {
  const [search, setSearch] = useState('');
  const [metricId, setMetricId] = useState(metrics[0]?.id || 'precision_at_5');
  const [order, setOrder] = useState('latest');
  const [filter, setFilter] = useState('all');
  useEffect(() => { if (metrics.length && !metrics.some(metric => metric.id === metricId)) setMetricId(metrics[0].id); }, [metrics, metricId]);
  const visible = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const rows = questions.map((question, index) => ({ question, index })).filter(({ question }) => {
      if (query && !question.question.toLocaleLowerCase().includes(query)) return false;
      const value = question.metrics?.[metricId];
      if (filter === 'zero') return value === 0;
      if (filter === 'positive') return value != null && value > 0;
      if (filter === 'unavailable') return value == null;
      if (filter === 'empty') return question.status === 'scored' && question.returned_count === 0;
      return true;
    });
    if (order === 'latest' || order === 'oldest') rows.sort((a, b) => {
      const left = resultTime(a.question.captured_at);
      const right = resultTime(b.question.captured_at);
      if (left == null && right == null) return a.index - b.index;
      if (left == null) return 1;
      if (right == null) return -1;
      return (order === 'latest' ? right - left : left - right) || a.index - b.index;
    });
    else if (order !== 'original') rows.sort((a, b) => {
      const left = a.question.metrics?.[metricId];
      const right = b.question.metrics?.[metricId];
      if (left == null && right == null) return a.index - b.index;
      if (left == null) return 1;
      if (right == null) return -1;
      return (order === 'highest' ? right - left : left - right) || a.index - b.index;
    });
    return rows;
  }, [questions, search, metricId, order, filter]);
  const reset = () => { setSearch(''); setMetricId(metrics[0]?.id || 'precision_at_5'); setOrder('latest'); setFilter('all'); };
  const activeMetric = metrics.find(metric => metric.id === metricId) || { label: 'Precision@5', unit: 'ratio' };
  return <section className="module-eval-panel operational-section">
    <h2>{mode === 'retrieval' ? 'Results per question' : mode === 'acquisition' ? 'Results per batch' : 'Results per output'}</h2><p>Search saved work, compare scores, or isolate zero results. Filters apply only to this list; overall scores stay the same.</p>
    <div className="question-result-filters">
      <label className="question-result-search">Search question<input type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Type a question or keywords…" /></label>
      <label>Metric<select value={metricId} onChange={event => { setMetricId(event.target.value); setOrder('highest'); }}>{metrics.map(metric => <option key={metric.id} value={metric.id}>{metric.label}</option>)}</select></label>
      <label>Sort<select value={order} onChange={event => setOrder(event.target.value)}><option value="latest">Latest first</option><option value="oldest">Oldest first</option><option value="original">Saved order</option><option value="highest">Highest score first</option><option value="lowest">Lowest score first</option></select></label>
      <label>Show<select value={filter} onChange={event => setFilter(event.target.value)}><option value="all">All results</option><option value="zero">Zero score</option><option value="positive">Non-zero score</option><option value="unavailable">Score unavailable / pending</option><option value="empty">No returned chunks</option></select></label>
      <button type="button" onClick={reset}>Reset filters</button>
    </div>
    <div className="question-order-toggle" role="group" aria-label="Result date order"><button type="button" aria-pressed={order === 'latest'} onClick={() => setOrder('latest')}>Latest first</button><button type="button" aria-pressed={order === 'oldest'} onClick={() => setOrder('oldest')}>Oldest first</button></div>
    <p role="status">Showing {visible.length} of {questions.length} questions. Zero/non-zero filters use the selected metric; unavailable scores are listed last when sorting.</p>
    {!visible.length && <p>No questions match these filters.</p>}
    {visible.map(({ question, index }) => <details key={`${question.id}-${index}`} className="cosine-question">
      <summary>{index + 1}. {question.question} <small>— {question.status === 'scored' ? `${mode === 'retrieval' ? `${question.relevant_count}/${question.returned_count} estimated relevant · ` : ''}${activeMetric.label} ${format(rowMetric(question, activeMetric))}` : question.status === 'pending' ? 'Calculating…' : question.reason_code === 'missing_retrieval_history' ? 'Unavailable — missing retrieval history' : 'Unavailable — missing scoring inputs'}</small>{question.status === 'pending' && <span className="module-eval-spinner evaluation-row-spinner" aria-hidden="true" />}</summary>
      <p>{resultTime(question.captured_at) == null ? 'Result date not recorded' : `Saved ${new Date(resultTime(question.captured_at)).toLocaleString()}`}</p>
      <div className="cosine-question-scores">{metrics.map(metric => <span key={metric.id}>{metric.label}: <strong><MetricValue metric={rowMetric(question, metric)} /></strong></span>)}</div>
      {question.source_evidence && <details className="cosine-chunk"><summary>Source comparison evidence{question.source_evidence.total ? ': ' + question.source_evidence.aligned + '/' + question.source_evidence.total + ' output statements aligned' : ''}</summary>
        <p>{question.source_evidence.reason || question.source_evidence.method}</p>
        {question.source_evidence.source_total != null && <p>{question.source_evidence.source_matched}/{question.source_evidence.source_total} saved source passages matched. Coverage is not completeness.</p>}
        {question.source_evidence.statements?.map((statement, position) => <article className="cosine-chunk" key={position}><p>{statement.statement}</p><small>{statement.aligned ? 'Estimated aligned' : 'Below threshold'} · cosine {statement.similarity.toFixed(4)} · source passage {statement.context_rank} · word offset {statement.word_offset}</small><details><summary>Read matched source text</summary><p>{statement.source_text}</p></details></article>)}
      </details>}
      {question.source_origin && <p>Retrieval route: {question.source_origin.replaceAll('_', ' ')} · Unit: {question.retrieval_unit?.replaceAll('_', ' ')}</p>}
      {question.reason ? <p>{question.reason}</p> : <>
        {question.corpus?.scope && <div className="cosine-chunk"><strong>{question.corpus.scope === 'candidate_pool' ? 'Estimated pool Recall@5' : 'Estimated local-collection Recall@5'} · {question.corpus.partial ? 'Partial snapshot' : 'Frozen snapshot'}</strong><p>Scope: {question.corpus.name}. {question.corpus.candidate_count} candidates · {question.corpus.readable_count} readable documents · {question.corpus.failed_count} failed · {question.corpus.duplicate_count || 0} duplicates{question.corpus.requested ? ` · target ${question.corpus.requested}` : ''}.</p><small>Collected: {question.corpus.snapshot_at} · version {question.corpus.version?.slice(0,16)}</small>{question.corpus.notes?.map((note, position) => <p key={position}>{note}</p>)}{question.corpus.failures?.length > 0 && <details><summary>Unreadable / missing sources ({question.corpus.failures.length})</summary>{question.corpus.failures.map((failure, position) => <p key={position}>{failure.url || failure.source}: {failure.reason}</p>)}</details>}</div>}
        {question.corpus?.total_relevant != null && <p>Relevant retrieved: {question.corpus.relevant_retrieved} / Total relevant in {question.corpus.scope === 'candidate_pool' ? 'readable candidate pool' : 'collection'}: {question.corpus.total_relevant} · Collection size: {question.corpus.size}</p>}
        {question.recall_reason && <p>{question.recall_reason}</p>}
        {question.chunks.map(chunk => <article key={`${chunk.rank}-${chunk.id}`} className="cosine-chunk"><strong>Rank {chunk.rank} · {chunk.id}</strong><p>Cosine: {chunk.similarity.toFixed(4)} · {chunk.relevant ? 'Estimated relevant' : 'Below threshold'} · threshold {threshold.toFixed(2)}</p><details><summary>Read chunk</summary><p style={{ whiteSpace: 'pre-wrap' }}>{chunk.text}</p></details></article>)}
      </>}
      {question.reference_type && <p>Reference provenance: {question.reference_type.replaceAll('_', ' ')}. Reference comparisons do not independently establish factual correctness.</p>}
      {Object.entries(question.metric_reasons || {}).map(([key, reason]) => <p key={key}>{metrics.find(metric => metric.id === key)?.label || key}: {reason}</p>)}
      {question.acquisition && <details><summary>Recorded execution counters</summary><dl>{Object.entries(question.acquisition).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{value}</dd></div>)}</dl></details>}
      {question.context_coverage && <details><summary>Context Recall evidence{question.context_coverage.total ? `: ${question.context_coverage.covered}/${question.context_coverage.total} reference statements covered` : ''}</summary><p>{question.context_coverage.reason || question.context_coverage.method}</p><p>Reference provenance: {question.context_coverage.reference_type?.replaceAll('_', ' ')}</p>{question.context_coverage.statements?.map((statement, position) => <article className="cosine-chunk" key={position}><p>{statement.statement}</p><small>{statement.covered ? 'Estimated covered' : 'Below coverage threshold'} · cosine {statement.similarity.toFixed(4)} · source context {statement.context_rank} · word offset {statement.word_offset}</small></article>)}</details>}
      {['legal_qa','research','agentic'].includes(module) && <ReferenceEditor module={module} sampleId={question.id} />}
    </details>)}
  </section>;
}

function ReferenceEditor({ module, sampleId }) {
  const [open, setOpen] = useState(false);
  const [reference, setReference] = useState('');
  const [revision, setRevision] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const url = `${EVAL_API}/annotation/${module}/${encodeURIComponent(sampleId)}`;
  const edit = async () => {
    setBusy(true); setMessage('');
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(10000) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || 'Could not load reference.');
      setReference(body.sample.reference || ''); setRevision(body.revision); setOpen(true);
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  };
  const save = async event => {
    event.preventDefault(); setBusy(true); setMessage('');
    try {
      const response = await fetch(url, { method:'PUT', headers:{'Content-Type':'application/json'}, signal:AbortSignal.timeout(10000),
        body:JSON.stringify({ revision, reference }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || 'Could not save reference.');
      setOpen(false); setMessage('Reference saved. Applicable scores will update automatically in the background.');
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  };
  return <div className="reference-editor">
    {!open && <button type="button" disabled={busy} onClick={edit}>{busy ? 'Loading reference…' : 'Add / edit reference'}</button>}
    {open && <form onSubmit={save}><label>Supplied reference {module === 'comprehension' ? 'field value' : module === 'summary' ? 'summary' : 'answer'}<textarea value={reference} onChange={event => setReference(event.target.value)} rows={6} required /></label><p>Use an independently prepared reference. It is saved as user-supplied; saving does not mark it as verified or substitute the generated answer.</p><button type="submit" disabled={busy || !reference.trim()}>{busy ? 'Saving…' : 'Save reference'}</button> <button type="button" disabled={busy} onClick={() => setOpen(false)}>Cancel</button></form>}
    {message && <p role="status">{message}</p>}
  </div>;
}

function MetricSection({ title, subtitle, metrics, onOpen }) {
  return <section className="module-eval-panel operational-section">
    <header><div><span className="operational-eyebrow">RESULTS</span><h2>{title}</h2><p>{subtitle}</p></div></header>
    <div className="operational-score-grid">{metrics.map((metric) => <button type="button" className={`operational-score is-${tone(metric)}`} key={metric.id} onClick={() => onOpen(metric)} aria-label={`Open details for ${metric.label}`}>
      <div className="operational-score-heading"><strong>{metric.label}</strong><span>{metric.unit === 'ratio' && metric.value != null ? tone(metric) : metric.pending_samples ? 'Calculating' : 'Unavailable'}</span></div>
      <b><MetricValue metric={metric} /></b>{metric.value != null && metric.pending_samples > 0 && <small className="evaluation-calculating" role="status"><span className="module-eval-spinner" aria-hidden="true" /> Calculating {metric.pending_samples} new result(s)…</small>}
      <p>{metric.description}</p>
      <code>{metric.formula}</code>
      {metric.unit === 'ratio' && metric.value != null && <div className="operational-track"><span style={{ width: `${Math.min(100, metric.value * 100)}%` }} /></div>}
      <small className="operational-open-hint">View calculation details →</small>
    </button>)}</div>
  </section>;
}

function MetricModal({ metric, report, onClose }) {
  const calculation = metric.description;
  return <div className="operational-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="operational-modal" role="dialog" aria-modal="true" aria-labelledby="metric-modal-title">
      <header><div><span className="operational-eyebrow">METRIC DETAILS</span><h2 id="metric-modal-title">{metric.label}</h2><p>{metric.description}</p></div><button type="button" onClick={onClose} aria-label="Close metric details">×</button></header>
      <div className="operational-modal-score"><span>Current aggregate score</span><strong>{format(metric)}</strong><small>Calculated across {metric.valid_samples ?? report?.samples ?? 0} scored retrieval run(s)</small></div>
      <div className="operational-modal-grid">
        <article><h3>Formula used</h3><code>{metric.formula}</code><p>{calculation}</p></article>
        <article className="operational-actual-calculation"><h3>Actual calculation</h3><code>{metric.actual_calculation || 'Refresh the evaluation to load the recorded calculation.'}</code><p>This uses the current saved execution records for this module.</p></article>
      </div>
      <div className="operational-modal-definitions"><h3>Inputs</h3><dl>{report?.mode ? <div><dt>Data source</dt><dd>{report.mode === 'acquisition' ? 'Recorded execution counters' : 'Saved output and original PDF/source text'}</dd></div> : <div><dt>K</dt><dd>Maximum requested chunks: {report?.k || 5}</dd></div>}<div><dt>Cosine threshold</dt><dd>{report?.threshold} (similarity estimates only)</dd></div><div><dt>Aggregation</dt><dd>Mean of available per-record scores</dd></div></dl></div>
      <footer><button type="button" onClick={onClose}>Close</button></footer>
    </section>
  </div>;
}
