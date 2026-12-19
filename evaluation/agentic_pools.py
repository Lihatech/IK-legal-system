"""Persisted Agentic Recall pools collected independently of model scoring/answers."""
import hashlib
import json
import logging
import sqlite3
import threading
import time
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


def now():
    return datetime.now(timezone.utc).isoformat()


def signatures(root):
    paths = ['Legal_QA/legal-qa-system/backend/cases_metadata.json', 'Legal_QA/legal-qa-system/backend/legal_vectors.faiss',
             'rbackend/vector_metadata.json', 'rbackend/vector_index.faiss',
             'agentic_ai/runtime/retrieved_sources.sqlite', 'agentic_ai/runtime/retrieved_sources.sqlite-wal']
    result = {}
    for name in paths:
        path = Path(root)/name
        result[name] = [path.stat().st_mtime_ns, path.stat().st_size] if path.exists() else None
    return result


def request_key(request):
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class AgenticPools:
    def __init__(self, root, collector=None):
        self.root = Path(root).resolve()
        self.path = self.root/'agentic_ai/runtime/evaluation_evidence.sqlite'
        self.collector = collector or self.collect
        self.stopping = threading.Event()
        self.thread = None

    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, content BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS recall_pools (id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL, payload TEXT, error TEXT, updated TEXT NOT NULL)')
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, samples):
        samples = [sample for sample in samples if sample.get('recall_pool_request', {}).get('seeds')]
        if not samples:
            return
        with self.db() as db:
            for sample in samples:
                request = sample.get('recall_pool_request')
                if request and request.get('seeds') and request.get('route') in ('vector_db','indian_kanoon','web'):
                    db.execute('INSERT OR IGNORE INTO recall_pools VALUES (?, ?, ?, NULL, NULL, ?)',
                               (request_key(request), json.dumps(request), 'queued', now()))

    def lookup(self, sample, with_text=False):
        request = sample.get('recall_pool_request')
        if not request:
            return None
        with self.db() as db:
            row = db.execute('SELECT status, payload, error FROM recall_pools WHERE id=?', (request_key(request),)).fetchone()
        if not row:
            return {'pending':True, 'reason':'Recall pool is queued for background collection.'}
        status, payload, error = row
        if status in ('queued','collecting'):
            return {'pending':True, 'reason':f'Recall pool is {status} in the background.'}
        if status == 'error':
            return {'reason':'Recall pool collection failed: '+str(error), 'pool_status':'error'}
        result = json.loads(payload)
        if not with_text:
            return {**result, 'chunks':{document['id']:None for document in result['documents']}, 'method':'document-window-max-v1'}
        chunks = {}
        with self.db() as db:
            for document in result['documents']:
                stored = db.execute('SELECT content FROM documents WHERE id=?', (document['id'],)).fetchone()
                if not stored:
                    return {'reason':'Saved pool evidence is missing. Pool Recall is unavailable.'}
                chunks[document['id']] = zlib.decompress(stored[0]).decode('utf-8')
        return {**result, 'chunks':chunks, 'method':'document-window-max-v1'}

    def put_document(self, doc):
        text = '\n'.join(doc.get('pages', []))
        if not text.strip():
            raise ValueError('No readable document text')
        identity = hashlib.sha256(text.encode()).hexdigest()
        with self.db() as db:
            db.execute('INSERT OR IGNORE INTO documents VALUES (?, ?)', (identity, zlib.compress(text.encode())))
        return {'id':identity, 'source':doc.get('source', {})}

    def collect(self, request):
        seeds = request['seeds']
        failures, errors = [], []
        documents = {}
        with self.db() as db:
            for row in seeds:
                if db.execute('SELECT 1 FROM documents WHERE id=?', (row['id'],)).fetchone():
                    documents[row['id']] = row
                else:
                    failures.append({'source':row['id'], 'reason':'Original candidate evidence is missing'})
        route = request['route']
        before = signatures(self.root)
        if route == 'vector_db':
            self.collect_local(documents, failures)
            changed = before != signatures(self.root) or (request.get('signatures') is not None and request['signatures'] != before)
            if changed:
                errors.append('Local stores changed since retrieval or during collection; this snapshot is partial.')
            if request.get('historical'):
                errors.append('Pool collected after the original run; its original index version was not recorded.')
            scope, requested, candidate_count = 'local_collection', None, len(documents)+len(failures)
        else:
            candidate_count, errors = self.collect_network(request, documents, failures)
            scope, requested = 'candidate_pool', 50
        if not documents:
            raise ValueError('No readable evidence is available')
        candidate_count = max(candidate_count, len(documents)+len(failures))
        version = hashlib.sha256(json.dumps(sorted(documents)).encode()).hexdigest()
        return {'name':f'{route.replace("_", " ").title()} '+('local collection snapshot' if scope == 'local_collection' else 'candidate pool'),
                'scope':scope, 'route':route, 'version':version, 'snapshot_at':now(), 'requested':requested,
                'candidate_count':candidate_count, 'readable_count':len(documents), 'failed_count':len(failures),
                'duplicate_count':max(0,candidate_count-len(documents)-len(failures)),
                'failures':failures, 'notes':errors, 'partial':bool(failures or errors), 'documents':list(documents.values())}

    def collect_local(self, documents, failures):
        """Enumerate the same document stores used by vector_candidates; no query/model calls."""
        def add(doc, label):
            try:
                row = self.put_document(doc)
                documents[row['id']] = row
            except Exception as exc:
                failures.append({'source':label, 'reason':str(exc)[:180]})
        cache = self.root/'agentic_ai/runtime/retrieved_sources.sqlite'
        if not any(path.exists() for path in (cache, self.root/'Legal_QA/legal-qa-system/backend/legal_vectors.faiss', self.root/'rbackend/vector_index.faiss')):
            failures.append({'source':'local stores', 'reason':'No active local stores are available; only the original candidates were preserved.'})
        if cache.exists():
            db = sqlite3.connect(f'{cache.as_uri()}?mode=ro', uri=True)
            try:
                for raw, in db.execute('SELECT document FROM sources'):
                    add(json.loads(raw), 'Agentic source cache')
            finally:
                db.close()
        folder = self.root/'Legal_QA/legal-qa-system/backend'
        if (folder/'legal_vectors.faiss').exists():
            from pypdf import PdfReader
            data = json.loads((folder/'cases_metadata.json').read_text(encoding='utf-8'))
            grouped = defaultdict(list)
            for row in data.get('chunks', []):
                grouped[row.get('case_id')].append(row)
            for case_id, records in grouped.items():
                first = records[0]
                try:
                    raw_path = first.get('source_path')
                    path = (self.root/raw_path).resolve() if raw_path else None
                    if path and path.is_relative_to(self.root) and path.is_file() and path.suffix.lower()=='.pdf' and path.stat().st_size <= 30*1024*1024:
                        original = (path.stat().st_mtime_ns, path.stat().st_size)
                        pages = [p.extract_text() or '' for p in PdfReader(str(path)).pages]
                        if original != (path.stat().st_mtime_ns, path.stat().st_size):
                            raise ValueError('Source PDF changed while reading')
                    else:
                        pages = [row.get('text','') for row in records]
                    add({'pages':pages, 'source':{'filename':first.get('case_name',str(case_id)), 'origin':'qa_vector_db'}}, str(case_id))
                except Exception as exc:
                    failures.append({'source':str(case_id), 'reason':str(exc)[:180]})
        folder = self.root/'rbackend'
        if (folder/'vector_index.faiss').exists():
            records = json.loads((folder/'vector_metadata.json').read_text(encoding='utf-8'))
            for key, row in records.items():
                add({'pages':[row.get('text','')], 'source':{'filename':row.get('filename',key), 'origin':'research_vector_db'}}, key)

    def collect_network(self, request, documents, failures):
        import requests
        from agentic_ai.acquisition import MAIN_BACKEND_URL, _official_search_queries, allowed_source_url, fetch_source
        route, query = request['route'], request['query']
        queries = [query] if route == 'indian_kanoon' else _official_search_queries(query)
        allowed = request.get('allowed_domains') or (['indiankanoon.org'] if route == 'indian_kanoon' else ['gov.in','nic.in'])
        def permitted(url):
            host = (urlsplit(url).hostname or '').lower().rstrip('.')
            return allowed_source_url(url, route) and any(host==domain or host.endswith('.'+domain) for domain in allowed)
        urls = {row.get('source',{}).get('url'):row for row in documents.values() if row.get('source',{}).get('url')}
        candidates, errors = {}, []
        for search_query in queries:
            if self.stopping.is_set():
                raise RuntimeError('Pool collection interrupted')
            try:
                response = requests.post(f'{MAIN_BACKEND_URL}/api/'+('ik-search' if route=='indian_kanoon' else 'google-search'),
                    json={'query':search_query, 'max_pages':5, 'num_results':50, 'allowed_domains':allowed}, timeout=(5,30))
                response.raise_for_status()
                payload = response.json()
                if not payload.get('success'):
                    raise ValueError('Search service rejected pool query')
                for row in payload.get('results', []):
                    identity = row.get('tid') or row.get('docid')
                    url = f'https://indiankanoon.org/doc/{identity}/' if route=='indian_kanoon' and str(identity).isdigit() else row.get('link','')
                    if permitted(url) and url not in candidates and len(candidates) < max(0,50-len(documents)):
                        if url not in urls:
                            candidates[url] = row.get('title','Source')
                if route=='indian_kanoon' or len(candidates)+len(documents)>=50:
                    break
            except Exception as exc:
                errors.append(f'Search query failed: {type(exc).__name__}: {str(exc)[:140]}')
        if errors and not candidates:
            raise RuntimeError('; '.join(errors))
        executor = ThreadPoolExecutor(max_workers=3)
        def read(url, title):
            doc = fetch_source(url, title, route)
            if not permitted(doc['source'].get('url',url)):
                raise ValueError('Redirected source is outside the permitted pool domains')
            return doc
        futures = {executor.submit(read,url,title):url for url,title in candidates.items()}
        done, pending = wait(futures, timeout=120)
        for future in done:
            url = futures[future]
            try:
                row = self.put_document(future.result())
                documents[row['id']] = row
            except Exception as exc:
                failures.append({'url':url, 'reason':f'{type(exc).__name__}: {str(exc)[:140]}'})
        for future in pending:
            future.cancel()
            failures.append({'url':futures[future], 'reason':'Pool read deadline exceeded'})
        executor.shutdown(wait=False, cancel_futures=True)
        return len(urls)+len(candidates), errors

    def process_one(self):
        with self.db() as db:
            row = db.execute("SELECT id, request FROM recall_pools WHERE status='queued' ORDER BY updated LIMIT 1").fetchone()
            if not row:
                return False
            key, raw = row
            if db.execute("UPDATE recall_pools SET status='collecting',updated=? WHERE id=? AND status='queued'", (now(),key)).rowcount != 1:
                return False
        try:
            payload = self.collector(json.loads(raw))
            with self.db() as db:
                db.execute("UPDATE recall_pools SET status='ready', payload=?, error=NULL, updated=? WHERE id=?", (json.dumps(payload),now(),key))
        except Exception as exc:
            with self.db() as db:
                db.execute("UPDATE recall_pools SET status='error', error=?, updated=? WHERE id=?", (f'{type(exc).__name__}: {str(exc)[:300]}',now(),key))
        return True

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stopping.clear()
        with self.db() as db:
            db.execute("UPDATE recall_pools SET status='queued' WHERE status='collecting'")
        def run():
            while not self.stopping.is_set():
                try:
                    if self.process_one():
                        continue
                except Exception:
                    logging.getLogger(__name__).exception('Agentic pool collector failed')
                self.stopping.wait(5)
        self.thread = threading.Thread(target=run, name='agentic-recall-pools', daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
