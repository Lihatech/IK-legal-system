import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';

export default function PdfEvidencePanel({ module, sampleId, allowReference, onReference, disabled }) {
  const [documents, setDocuments] = useState([]);
  const [documentId, setDocumentId] = useState('');
  const [query, setQuery] = useState('');
  const [items, setItems] = useState([]);
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState([]);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [suggested, setSuggested] = useState([]);
  const refresh = async () => {
    const response = await fetch(`${EVAL_API}/evidence/documents`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error('Could not load PDF evidence.');
    setDocuments((await response.json()).documents);
  };
  useEffect(() => {
    refresh().catch((error) => setNotice(error.message));
    let active = true;
    fetch(`${EVAL_API}/evidence/matches/${module}/${encodeURIComponent(sampleId)}`, { signal: AbortSignal.timeout(8000) }).then((r) => r.ok ? r.json() : { matches: [] }).then((data) => { if (active) setSuggested(data.matches); }).catch(() => {});
    return () => { active = false; };
  }, [module, sampleId]);
  useEffect(() => {
    if (!documentId) { setItems([]); return; }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetch(`${EVAL_API}/evidence/passages/${documentId}?query=${encodeURIComponent(query)}&offset=${offset}`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]) })
        .then(async (r) => { if (!r.ok) throw new Error('Could not load source passages.'); return r.json(); })
        .then((data) => { setItems(data.items); setTotal(data.total); }).catch((error) => { if (!controller.signal.aborted) setNotice(error.message); });
    }, 200);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [documentId, query, offset]);
  const index = async () => {
    setBusy(true); setNotice('Reading local PDFs and indexing their exact page text. No AI calls.');
    try {
      const response = await fetch(`${EVAL_API}/evidence/index`, { method: 'POST', signal: AbortSignal.timeout(120000) });
      if (!response.ok) throw new Error('PDF indexing failed.');
      const data = await response.json();
      setNotice(`${data.files_found} files found; ${data.indexed} indexed; ${data.cached} unchanged. ${data.errors.length ? data.errors.map((item) => `${item.filename}: ${item.error}`).join('; ') : 'No extraction errors.'}`);
      await refresh();
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  const select = (passage) => {
    const next = selected.some((item) => item.id === passage.id) ? selected.filter((item) => item.id !== passage.id) : [...selected, passage];
    setSelected(next);
    onReference(next.map((item) => item.text).join('\n\n'), next.map((item) => item.id));
  };
  return <section className="border rounded p-4 space-y-3">
    <h3>Original PDF evidence</h3><p>Browse actual extracted pages. Source presence does not establish relevance or legal correctness. Page numbers are physical PDF pages.</p>
    <button type="button" className="app-button" disabled={busy || disabled} onClick={index}>{busy ? 'Indexing PDFs…' : 'Index available PDFs'}</button><p role="status">{notice}</p>
    {suggested.length > 0 && <p>Exact saved-text matches: {suggested.map((doc) => <button className="underline mr-3" type="button" key={doc.document_id} onClick={() => { setDocumentId(doc.document_id); setOffset(0); }}>{doc.filename}</button>)}</p>}
    <label className="block">Source judgment<select className="block w-full border rounded p-2" value={documentId} onChange={(event) => { setDocumentId(event.target.value); setOffset(0); }}><option value="">Choose an indexed PDF</option>{documents.map((doc) => <option key={doc.id} value={doc.id}>{doc.filename} · {doc.pages} pages</option>)}</select></label>
    {documentId && <><a className="underline" href={`${EVAL_API}/evidence/pdf/${documentId}`} target="_blank" rel="noopener noreferrer">Open original PDF to verify layout and page references</a><label className="block">Find exact text in this judgment<input type="search" className="block w-full border rounded p-2" value={query} onChange={(event) => { setQuery(event.target.value); setOffset(0); }} /></label><p>{total} source passages · displaying {items.length}</p>
      <div className="max-h-96 overflow-auto space-y-3">{items.map((passage) => <article className="border rounded p-3" key={passage.id}><strong>PDF page {passage.page}</strong><p className="whitespace-pre-wrap text-sm">{passage.text}</p>{allowReference && <button type="button" className="app-button" disabled={disabled} onClick={() => select(passage)}>{selected.some((item) => item.id === passage.id) ? 'Remove from reference' : 'Use exact passage as reference'}</button>}</article>)}</div>
      <div className="flex gap-3"><button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset-30))}>Previous passages</button><button type="button" disabled={offset+30 >= total} onClick={() => setOffset(offset+30)}>Next passages</button></div></>}
    {allowReference && selected.length > 0 && <p>{selected.length} passages selected. Verify that they answer the question before saving. Editing the reference manually clears its exact-excerpt binding.</p>}
  </section>;
}
