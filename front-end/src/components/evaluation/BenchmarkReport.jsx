import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';

const pct = (value, unit) => value == null ? 'No valid score' : unit === 'ms' ? `${value.toFixed(1)} ms` : `${(value * 100).toFixed(1)}%`;

export default function BenchmarkReport({ module, result, catalog, checkSources = true }) {
  const [sourceAudit, setAudit] = useState(null);
  const audit = checkSources && module === 'comprehension' ? sourceAudit : null;
  const [runs, setRuns] = useState([]);
  const [notice, setNotice] = useState('');
  const [rebuilding, setRebuilding] = useState(false);
  useEffect(() => {
    if (!rebuilding) return undefined;
    let active = true;
    const timer = setInterval(async () => {
      try {
        const response = await fetch(`${EVAL_API}/status`);
        if (!response.ok) return;
        const status = (await response.json())[module]?.job;
        if (!active || !status || status.status === 'running') return;
        if (status.status === 'done') {
          const updated = await fetch(`${EVAL_API}/benchmark-audit/${module}`).then((r) => r.json());
          if (!active) return;
          setAudit(updated);
          setNotice(updated.valid ? 'Benchmark rebuilt successfully. Refresh the page to load the new evaluation targets.' : 'The rebuild finished but the source audit still fails. Review the affected samples.');
        } else {
          setNotice(`Rebuild failed. ${status.stderr_tail || status.message || status.stdout_tail || 'Check the evaluation service logs.'} The previous dataset was preserved.`);
        }
        setRebuilding(false);
      } catch { /* Retry transient connection failures on the next poll. */ }
    }, 2000);
    return () => { active = false; clearInterval(timer); };
  }, [rebuilding, module]);
  useEffect(() => {
    let active = true;
    Promise.all([
      fetch(`${EVAL_API}/benchmark-audit/${module}`).then((r) => r.ok ? r.json() : null),
      fetch(`${EVAL_API}/runs/${module}`).then((r) => r.ok ? r.json() : { runs: [] }),
    ]).then(([data, history]) => { if (active) { setAudit(data); setRuns(history.runs); } }).catch(() => {});
    return () => { active = false; };
  }, [module, result]);
  const meta = result?.metadata || {};
  const label = (key) => catalog.find((metric) => metric.id === key)?.label || key;
  const rebuild = async () => {
    setRebuilding(true);
    setNotice('Rebuilding the benchmark from original source files. Reference generation uses the configured model.');
    try {
      const response = await fetch(`${EVAL_API}/build/comprehension`, { method: 'POST' });
      const body = await response.json().catch(() => ({}));
      if (response.status !== 409 && !response.ok) throw new Error(body.detail || 'Could not start the rebuild.');
      setNotice('Rebuilding benchmark: locating original PDFs and generating references. Progress will update here automatically.');
    } catch (error) { setRebuilding(false); setNotice(error.message); }
  };
  return <section className="module-eval-panel module-eval-results-panel">
    <div className="module-eval-results-heading"><div><span>Benchmark quality</span><h2>Source alignment and run evidence</h2><p>References: {audit?.reference_type || meta.reference_type || 'unknown'}. Automatically generated references require lawyer review before research claims.</p></div></div>
    {audit && !audit.valid && <div className="module-eval-notice is-error" role="alert"><strong>Benchmark needs rebuilding.</strong> {audit.rejected?.length || 0} samples lack verified source provenance. Scoring is blocked to prevent misleading comparisons.<details><summary>Show affected samples</summary>{audit.rejected?.map((item) => <p key={item.id}>{item.id} · {item.field}: {item.reasons.join(' ')}</p>)}</details><button className="module-eval-run-button" onClick={rebuild}>Rebuild from original judgment files</button></div>}
    {notice && <p role="status">{rebuilding && <span className="module-eval-spinner" />} {notice}</p>}
    {meta.run_id ? <p>Run {meta.run_id} · {meta.n_samples} samples · Evaluator {meta.evaluator_version}</p> : result && <p className="module-eval-notice is-error">Legacy scores: run isolation and source alignment were not recorded. Use a new verified run for comparisons.</p>}
    {meta.metric_failures?.map((failure, index) => <p className="module-eval-notice is-error" key={index}>{failure}</p>)}
    {meta.valid_sample_counts && <details open><summary>Valid samples by metric</summary>{Object.entries(meta.valid_sample_counts).map(([key, count]) => <p key={key}>{label(key)}: {count} / {meta.n_samples}{count === 0 ? ' — no valid scores; inspect evaluator failure details.' : ''}</p>)}</details>}
    {meta.per_field_metrics && <details><summary>Per-field scores</summary>{Object.entries(meta.per_field_metrics).map(([field, values]) => <div key={field}><h3>{field}</h3>{Object.entries(values).map(([key, value]) => <p key={key}>{label(key)}: {pct(value, catalog.find((metric) => metric.id === key)?.unit)}</p>)}</div>)}</details>}
    <details><summary>Previous evaluation runs ({runs.length})</summary>{runs.map((run, index) => <div key={run.metadata.run_id || index}><h3>{run.metadata.run_timestamp} · {run.metadata.n_samples} samples</h3><p>Target: {run.metadata.evaluation_target || 'legacy'} · Dataset: {run.metadata.dataset_version || 'unrecorded'}</p>{Object.entries(run.aggregate).map(([key, value]) => <p key={key}>{label(key)}: {pct(value, catalog.find((metric) => metric.id === key)?.unit)}</p>)}</div>)}</details>
  </section>;
}
