import { useState } from 'react';
import { MAIN_API } from '../../config/api';
import './SourceFinder.css';

const names = { vector_db:'Knowledge base', indian_kanoon:'Indian Kanoon', web:'Official web sources' };
const statuses = { selected:'Evidence found', no_sufficient_evidence:'No sufficient match', unavailable:'Unavailable' };
const publicLink = value => /^https?:\/\//i.test(value || '') ? value : undefined;

export function SourceTrail({ data }) {
  if (!data?.stages?.length) return null;
  return <details className="source-trail"><summary>Sources checked{data.route ? ': ' + names[data.route] : ''}</summary><ol>
    {data.stages.map((stage,index) => <li key={stage.route + index}><strong>{names[stage.route] || stage.route}</strong> — {statuses[stage.status] || stage.status}
      {stage.candidate_count != null && <small> · {stage.candidate_count} readable candidate(s)</small>}
      {stage.accesses?.filter(access => access.status !== 'attempting').map((access,i) => <p key={i}>{publicLink(access.url) ? <a href={access.url} target="_blank" rel="noopener noreferrer">{access.title || access.url}</a> : access.title} · {access.status === 'accessed' ? 'Read source text' : 'Access failed'}{access.status === 'failed' ? ': ' + access.detail : ''}</p>)}
      {stage.notes?.length > 0 && <details><summary>Details</summary>{stage.notes.map((note,i) => <p key={i}>{note}</p>)}</details>}
    </li>)}
  </ol></details>;
}

export default function SourceFinder({ darkMode=false, purpose='complete judgment', onUse, actionLabel='Use this source', disabled=false }) {
  const [query,setQuery] = useState('');
  const [busy,setBusy] = useState(false);
  const [using,setUsing] = useState(null);
  const [data,setData] = useState(null);
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  const search = async event => {
    event.preventDefault(); setBusy(true); setError(''); setNotice(''); setData(null);
    try {
      const response = await fetch(MAIN_API + '/source-search', { method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({query:query.trim(),purpose}), signal:AbortSignal.timeout(600000) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'Could not search legal sources.');
      setData(body);
      if (!body.success) setError(body.message);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  const useSource = async source => {
    setUsing(source.id); setError(''); setNotice('');
    try { await onUse(source); setNotice('Source processed and saved.'); }
    catch (failure) { setError(failure.message); }
    finally { setUsing(null); }
  };
  return <section className={'source-finder' + (darkMode ? ' is-dark' : '')}>
    <h2>Find a judgment</h2><p>Enter a case name or legal question. Search checks the knowledge base, then Indian Kanoon, then official web sources when more evidence is needed.</p>
    <form onSubmit={search}><label>Case name or question<input value={query} onChange={event => setQuery(event.target.value)} minLength={3} maxLength={4000} required placeholder="e.g. Goverdhan v. State of Chhattisgarh, 2025 INSC 47" /></label><button type="submit" disabled={busy || using || disabled}>{busy ? 'Searching…' : 'Find source'}</button></form>
    {busy && <p className="source-busy" role="status"><span className="source-spinner" aria-hidden="true" /> Searching and reading source evidence. This can take a few minutes.</p>}
    {error && <p className="source-error" role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    <SourceTrail data={data} />
    {data?.results?.map(source => <article className="source-found" key={source.id}><strong>{source.title}</strong><small>{names[data.route] || source.origin} · {source.pages} stored page/excerpt(s){source.selected ? ' · Selected evidence' : ''}</small><p>{source.excerpt}</p><div className="source-actions">
      {publicLink(source.url) && <a href={source.url} target="_blank" rel="noopener noreferrer">Open original source</a>}
      <a href={MAIN_API + '/source/' + source.id} download>Download extracted text</a>
      {onUse && <button type="button" disabled={busy || !!using || disabled} onClick={() => useSource(source)}>{using === source.id ? 'Processing source…' : actionLabel}</button>}
    </div></article>)}
  </section>;
}
