import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';
import PdfEvidencePanel from './PdfEvidencePanel';
import CandidateJudgments from './CandidateJudgments';

export default function EvaluationAnnotations({ module, sampleId, mode, onSaved, disabled }) {
  const [record, setRecord] = useState(null);
  const [reference, setReference] = useState('');
  const [ids, setIds] = useState('[]');
  const [labels, setLabels] = useState('{}');
  const [complete, setComplete] = useState(false);
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const [passageIds, setPassageIds] = useState([]);
  const [reviewer, setReviewer] = useState('');
  const [reviewed, setReviewed] = useState(false);
  const [poolVersion, setPoolVersion] = useState(null);
  const [importNotice, setImportNotice] = useState('');
  const importFile = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setSaving(true);
    try {
      const data = JSON.parse(await file.text());
      const samples = Array.isArray(data) ? data : data.samples;
      const response = await fetch(`${EVAL_API}/import/${module}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ samples }), signal: AbortSignal.timeout(15000) });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Invalid benchmark JSON.');
      setImportNotice(`Imported ${result.n_samples} samples; the previous dataset was archived.`); onSaved();
    } catch (error) { setImportNotice(error.message); }
    finally { setSaving(false); event.target.value = ''; }
  };
  useEffect(() => {
    if (!sampleId) return;
    let active = true;
    setRecord(null); setNotice(''); setPassageIds([]); setReviewed(false); setReviewer(''); setPoolVersion(null);
    fetch(`${EVAL_API}/annotation/${module}/${encodeURIComponent(sampleId)}`, { signal: AbortSignal.timeout(8000) })
      .then(async (response) => { if (!response.ok) throw new Error('Could not load annotation data.'); return response.json(); })
      .then((data) => { if (active) { setRecord(data); setReference(data.sample.reference || ''); setIds(JSON.stringify(data.sample.retrieved_ids || [], null, 2)); setLabels(JSON.stringify(data.sample.relevance_labels || {}, null, 2)); setComplete(Boolean(data.sample.judgments_complete)); } })
      .catch((error) => { if (active) setNotice(error.message); });
    return () => { active = false; };
  }, [module, sampleId]);
  const retrieval = mode === 'Retrieval quality';
  const gradeFor = (id) => { try { return JSON.parse(labels)[id] ?? ''; } catch { return ''; } };
  const grade = (id, value) => {
    try {
      const current = JSON.parse(labels);
      if (value === '') delete current[id]; else current[id] = Number(value);
      setLabels(JSON.stringify(current, null, 2));
    } catch { setNotice('Fix the relevance JSON before editing grades.'); }
  };
  const save = async () => {
    setSaving(true); setNotice('');
    try {
      const payload = retrieval ? { retrieved_ids: JSON.parse(ids), relevance_labels: JSON.parse(labels), judgments_complete: complete, candidate_pool_version: poolVersion } : { reference, reference_passage_ids: passageIds, reviewer, reference_reviewed: reviewed };
      const response = await fetch(`${EVAL_API}/annotation/${module}/${encodeURIComponent(sampleId)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision: record.revision, ...payload }), signal: AbortSignal.timeout(8000) });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Invalid annotation format.');
      setRecord((current) => ({ ...current, revision: body.revision })); setNotice('Annotations saved. Metric availability has been refreshed.'); onSaved();
    } catch (error) { setNotice(error.message); }
    finally { setSaving(false); }
  };
  return <section className="module-eval-panel module-eval-target-panel"><details key={`${module}-${sampleId}-${mode}`} open={Boolean(sampleId)}><summary>Review / provide {retrieval ? 'retrieval relevance judgments' : 'reference answer'}</summary>
    {!sampleId ? <p>Select Latest result or Saved result to edit annotations for one sample. Benchmark uses the annotations saved for each sample.</p> : !record ? <p>{notice || 'Loading annotation data…'}</p> : <div className="space-y-4 mt-4">
      <p><strong>Sample:</strong> {record.sample.user_input}</p><p><strong>Generated output:</strong> {record.sample.response}</p>
      <PdfEvidencePanel key={`${module}-${sampleId}`} module={module} sampleId={sampleId} allowReference={!retrieval} disabled={disabled || saving} onReference={(text, ids) => { setReference(text); setPassageIds(ids); setReviewed(false); }} />
      {retrieval && <p>Grade the returned results below, then Save annotations to enable Precision@5, MRR@5 and Hit Rate@5. Recall, F1, MAP and nDCG also require a complete judged candidate pool. No reference answer is needed for these retrieval metrics.</p>}
      {retrieval && ['legal_qa', 'research'].includes(module) && <CandidateJudgments module={module} gradeFor={gradeFor} onGrade={grade} onPool={setPoolVersion} disabled={disabled || saving} />}
      {!retrieval && <div><label className="block">Reviewer name<input className="block w-full border rounded p-2" value={reviewer} onChange={(event) => setReviewer(event.target.value)} disabled={disabled || saving} /></label><label className="flex gap-2"><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} disabled={disabled || saving} />I reviewed this reference against the original source and confirm it answers this question. This records my review; it does not certify legal qualifications.</label></div>}
      {retrieval && record.sample.retrieved_ids?.map((id, index) => <article className="border rounded p-3" key={`${id}-${index}`}><strong>Rank {index+1} · {id}</strong><p className="whitespace-pre-wrap">{record.sample.retrieved_contexts?.[index] || 'Passage text was not captured for this historical result.'}</p><label>Relevance grade <select className="border rounded p-2" value={gradeFor(id)} disabled={disabled || saving} onChange={(event) => grade(id, event.target.value)}><option value="">Unjudged</option><option value="0">0 — Irrelevant</option><option value="1">1 — Marginal</option><option value="2">2 — Relevant</option><option value="3">3 — Highly relevant</option></select></label></article>)}
      {retrieval ? <><p>Use the actual returned chunk IDs in ranked order. Grade every retrieved chunk and the full judged pool: 0 irrelevant, 1 marginal, 2 relevant, 3 highly relevant. Include relevant chunks the retriever missed.</p><label className="block">Ranked chunk IDs (JSON array)<textarea className="block w-full border rounded p-3" rows={4} value={ids} onChange={(event) => setIds(event.target.value)} disabled={disabled || saving} /></label><label className="block">Relevance judgments (JSON object)<textarea className="block w-full border rounded p-3" rows={5} value={labels} onChange={(event) => setLabels(event.target.value)} disabled={disabled || saving} /></label><label className="flex gap-2"><input type="checkbox" checked={complete} onChange={(event) => setComplete(event.target.checked)} disabled={disabled || saving} />I confirm these judgments cover the complete evaluation candidate pool, including relevant chunks not retrieved.</label></> : <><p>Reference provenance: {record.reference_type}. Saving your edit labels it user-supplied; this does not certify lawyer approval.</p><label className="block">Reference answer<textarea className="block w-full border rounded p-3" rows={6} value={reference} onChange={(event) => { setReference(event.target.value); setPassageIds([]); setReviewed(false); }} disabled={disabled || saving} /></label></>}
      <button type="button" className="app-button" onClick={save} disabled={disabled || saving}>{saving ? 'Saving…' : 'Save annotations'}</button><p role="status">{notice}</p>
    </div>}
  </details><details className="mt-4"><summary>Import a reference / retrieval benchmark</summary><p>Choose a JSON file containing a samples array. This replaces the active benchmark and archives its previous version. Imported references are labelled user-supplied, not lawyer-certified.</p><pre className="overflow-auto p-3 text-xs">{JSON.stringify({ samples: [{ id: 'Q1', user_input: 'Question', response: 'System answer', reference: 'Verified reference answer', retrieved_ids: ['C2', 'C1'], relevance_labels: { C1: 3, C2: 0, C3: 2 }, judgments_complete: true }] }, null, 2)}</pre><label className="block">Benchmark JSON file<input className="block p-3" type="file" accept=".json,application/json" onChange={importFile} disabled={disabled || saving} /></label><p role="status">{importNotice}</p></details></section>;
}
