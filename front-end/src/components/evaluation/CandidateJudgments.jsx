import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';

export default function CandidateJudgments({ module = 'legal_qa', gradeFor, onGrade, onPool, disabled }) {
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState({ items: [], total: 0, pool_size: 0 });
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetch(`${EVAL_API}/evidence/candidates/${module}?query=${encodeURIComponent(query)}&offset=${offset}`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]) })
        .then(async (response) => { if (!response.ok) throw new Error('Could not load current retrieval index chunks.'); return response.json(); })
        .then((result) => { setData(result); setError(''); onPool(result.pool_version); })
        .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, offset, onPool, module]);
  return <details className="border rounded p-3"><summary>Judge actual {module === 'research' ? 'Document Reference documents' : 'QA-index chunks'}, including missed results</summary><p>{data.pool_size} actual current-index candidates. Search narrows the display only. Confirming a complete current-index pool requires a grade for every candidate; unjudged candidates are never treated as irrelevant. Historical or external results outside this index need their own complete benchmark pool.</p>
    <label>Find a case or exact phrase<input className="block w-full border rounded p-2" type="search" value={query} onChange={(event) => { setQuery(event.target.value); setOffset(0); }} /></label><p role="status">{error}</p>
    <div className="max-h-96 overflow-auto">{data.items.map((item) => <article className="border rounded p-3 mt-3" key={item.id}><strong>{item.case_name}</strong><p>Pages: {item.page_refs.join(', ') || 'Not recorded'}</p><p className="whitespace-pre-wrap text-sm">{item.text}</p><label>Relevance<select className="border p-2 rounded" disabled={disabled} value={gradeFor(item.id)} onChange={(event) => onGrade(item.id, event.target.value)}><option value="">Unjudged</option>{[0,1,2,3].map((value) => <option value={value} key={value}>{value} — {['Irrelevant','Marginal','Relevant','Highly relevant'][value]}</option>)}</select></label></article>)}</div>
    <div className="flex gap-3"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0,offset-20))}>Previous</button><button type="button" disabled={offset+20 >= data.total} onClick={() => setOffset(offset+20)}>Next</button></div>
  </details>;
}
