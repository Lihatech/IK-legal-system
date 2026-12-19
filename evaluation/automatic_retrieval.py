"""Persistent cosine cache and automatic workspace backfill. HTTP never loads a model."""
import hashlib
import json
import logging
import math
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone

from cosine_metrics import MODEL, PendingScore, calculate, cosine
from retrieval_corpus import load_corpus, run_key, text_id, recorded_corpus
from context_coverage import coverage_key, coverage_result, statements, windows

log = logging.getLogger(__name__)


def score_key(query, text, method=None):
    parts = [MODEL, query, text]
    if method:
        parts.append(method)
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class AutomaticRetrieval:
    def __init__(self, dataset_dir, cache_path, modules, sync, scorer=cosine, interval=15):
        self.dataset_dir = Path(dataset_dir)
        self.cache_path = Path(cache_path)
        self.modules, self.sync, self.scorer = modules, sync, scorer
        self.interval = interval
        self.stop_event, self.wake_event = threading.Event(), threading.Event()
        self.thread = None
        self.import_thread = None
        self.import_wake = threading.Event()
        self.import_ready = threading.Event()
        self.sync_lock = threading.Lock()
        self.import_state = {module:{} for module in modules}
        self.state = {module: {'phase': 'queued', 'message': 'Automatic backfill is starting.'} for module in modules}
        from agentic_pools import AgenticPools
        self.pools = AgenticPools(self.dataset_dir.parent.parent)

    @contextmanager
    def connect(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.cache_path, timeout=5)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS cosine_scores (key TEXT PRIMARY KEY, score REAL NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS corpus_scores (key TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS passage_vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS context_coverage (key TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            with db:
                yield db
        finally:
            db.close()

    def samples(self, module):
        path = self.dataset_dir / f'{module}.json'
        data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        default_type = data.get('metadata', {}).get('reference_type', 'provided_reference_unverified')
        samples = [{**sample, 'metadata': {'reference_type':default_type, **sample.get('metadata', {})}} for sample in data.get('samples', [])]
        if module == 'legal_qa':
            from qa_runs import combine
            samples = combine(samples)
        return samples

    def prepare_coverage(self, module, sample):
        claims, passages = statements(sample), windows(sample)
        if not claims or not passages:
            return
        key = coverage_key(sample)
        with self.connect() as db:
            if db.execute('SELECT 1 FROM context_coverage WHERE key=?', (key,)).fetchone():
                return
        by_id = {text_id(window['text']):window for window in passages}
        corpus = {'chunks': {key:window['text'] for key, window in by_id.items()}}
        payload = []
        for claim in claims:
            scores = self.collection_scores(module, claim, corpus, {})
            if scores is None:
                return
            best = max(scores, key=scores.get)
            payload.append({'statement':claim, 'similarity':scores[best],
                'context_rank':by_id[best]['context_rank'], 'word_offset':by_id[best]['word_offset']})
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO context_coverage VALUES (?, ?)', (key, json.dumps(payload)))

    def prepare_source_alignment(self, module, sample):
        from source_alignment import cache_key, parts
        claims, passages = parts(sample)
        if not claims or not passages:
            return
        key = cache_key(sample)
        with self.connect() as db:
            if db.execute('SELECT 1 FROM context_coverage WHERE key=?', (key,)).fetchone():
                return
        by_id = {text_id(p['text']):p for p in passages}
        source = {'chunks':{key:p['text'] for key,p in by_id.items()}}
        maxima = {key:-1.0 for key in by_id}
        evidence = []
        for claim in claims:
            values = self.collection_scores(module, claim, source, {})
            if values is None:
                return
            best = max(values, key=values.get)
            evidence.append({'statement':claim, 'similarity':values[best],
                'context_rank':by_id[best]['context_rank'], 'word_offset':by_id[best]['word_offset'],
                'source_text':by_id[best]['text']})
            for identity,value in values.items():
                maxima[identity] = max(maxima[identity], value)
        payload = {'statements':evidence, 'source_maxima':list(maxima.values())}
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO context_coverage VALUES (?, ?)', (key,json.dumps(payload)))

    def cached(self):
        with self.connect() as db:
            return dict(db.execute('SELECT key, score FROM cosine_scores'))

    def collection_scores(self, module, query, corpus, scores):
        """Embed each passage once in small batches, then use matrix cosine."""
        if self.scorer is not cosine:
            return {key: float(self.scorer(query, text)) for key, text in corpus['chunks'].items()}
        import numpy as np
        from cosine_metrics import _model, _embedding
        with self.connect() as db:
            stored = dict(db.execute('SELECT key, vector FROM passage_vectors'))
        items = list(corpus['chunks'].items())
        def vector_key(text):
            return score_key('', text)
        missing = [(key, text) for key, text in items if vector_key(text) not in stored]
        for start in range(0, len(missing), 8):
            if self.stop_event.is_set():
                return None
            batch = missing[start:start+8]
            self.state[module] = {'phase': 'scoring', 'question': query,
                'message': f'Preparing collection embeddings: {len(items)-len(missing)+start}/{len(items)} passages saved. First-time model loading may take longer.'}
            vectors = _model().encode([text for _, text in batch], batch_size=8,
                normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
            if not np.isfinite(vectors).all():
                raise ValueError('Non-finite passage embeddings')
            with self.connect() as db:
                for (_, text), vector in zip(batch, vectors):
                    raw = np.asarray(vector, dtype=np.float32).tobytes()
                    db.execute('INSERT OR REPLACE INTO passage_vectors VALUES (?, ?)', (vector_key(text), raw))
                    stored[vector_key(text)] = raw
        self.state[module] = {'phase': 'scoring', 'question': query,
            'message': f'Collection ready: {len(items)}/{len(items)} passages. Calculating question Recall.'}
        matrix = np.stack([np.frombuffer(stored[vector_key(text)], dtype=np.float32) for _, text in items])
        query_vector = np.asarray(_embedding(query), dtype=np.float32)
        values = np.clip(matrix @ query_vector, -1, 1)
        if not np.isfinite(values).all():
            raise ValueError('Non-finite collection similarities')
        return {key: float(value) for (key, _), value in zip(items, values)}

    def report(self, module, threshold):
        with self.connect() as db:
            coverage_scores = dict(db.execute('SELECT key, payload FROM context_coverage'))
        def coverage_lookup(sample):
            payload = coverage_scores.get(coverage_key(sample))
            return coverage_result(sample, threshold, json.loads(payload) if payload else None)
        if module in ('summary', 'comprehension', 'document_retrieval'):
            from module_reports import report as module_report
            from source_alignment import cache_key as source_key, result as source_result
            def source_lookup(sample):
                payload = coverage_scores.get(source_key(sample))
                return source_result(sample, threshold, json.loads(payload) if payload else None)
            report = module_report(module, self.samples(module), threshold, coverage_lookup, source_lookup)
            report['background'] = dict(self.state[module])
            report['embedding_model'] = MODEL
            return report
        scores = self.cached()
        def lookup(query, text):
            key = score_key(query, text, 'document-window-max-v1' if module=='agentic' else None)
            if key not in scores:
                raise PendingScore()
            return scores[key]
        corpus = load_corpus(self.dataset_dir.parent.parent, module)
        with self.connect() as db:
            corpus_scores = dict(db.execute('SELECT key, payload FROM corpus_scores'))
        def universe(query, contexts, sample=None):
            pool = self.pools.lookup(sample or {}) if module=='agentic' else None
            if pool and not pool.get('chunks'):
                return pool
            selected_corpus = pool or recorded_corpus(sample or {}, corpus)
            if not contexts:
                return {'reason': 'No retrieved passage text was saved for this question; collection Recall cannot be aligned.'}
            if not selected_corpus or not selected_corpus['chunks']:
                return {'reason': 'No complete local indexed collection is available for this module.'}
            info = {key: value for key, value in selected_corpus.items() if key not in ('chunks','documents')}
            if selected_corpus.get('partial'):
                info['reason'] = 'Partial snapshot: Recall covers the saved readable evidence only; failed or changed sources are not assumed irrelevant.'
            info['size'] = len(selected_corpus['chunks'])
            if any(text_id(text) not in selected_corpus['chunks'] for text in contexts):
                return dict(info, reason='Saved results do not match this current index snapshot. Run the question again against the current index.')
            payload = corpus_scores.get(run_key(query, selected_corpus))
            if payload is None:
                return dict(info, pending=True, reason='Full-collection cosine scoring is queued in the background.')
            return dict(info, scores=json.loads(payload))
        report = calculate(self.samples(module), threshold=threshold, scorer=lookup, corpus_lookup=universe,
            coverage_lookup=coverage_lookup)
        if module == 'agentic':
            from agentic_metrics import augment
            report = augment(report, self.samples(module))
        report['collection'] = {key: value for key, value in (corpus or {}).items() if key != 'chunks'}
        report['collection']['size'] = len(corpus['chunks']) if corpus else 0
        report['background'] = dict(self.state[module])
        report['pending_samples'] = sum(row['status'] == 'pending' for row in report['questions'])
        report['recall_pending_samples'] = sum(row.get('corpus', {}).get('pending', False) for row in report['questions'])
        for metric in report['metrics']:
            if metric['id'] in ('precision_at_5','hit_rate_at_5','dcg_at_5','ndcg_at_5','context_precision'):
                metric['pending_samples'] = report['pending_samples']
            elif metric['id'] in ('recall_at_5', 'f1_at_5'):
                metric['pending_samples'] = report['recall_pending_samples']
            elif metric['id'] == 'context_recall':
                metric['pending_samples'] = sum(row.get('context_coverage', {}).get('pending', False) for row in report['questions'])
        return report

    def sync_once(self):
        # This loop must remain independent of embedding and pool-scoring work.
        with self.sync_lock:
            for module in self.modules:
                try:
                    self.sync(module)
                    self.import_state[module] = {'status':'ready', 'updated_at':datetime.now(timezone.utc).isoformat()}
                    if self.state[module]['phase'] in ('queued','syncing','error'):
                        self.state[module] = {'phase':'ready', 'message':'Saved work imported; scores update in the background.'}
                except Exception as exc:
                    log.exception('Automatic retrieval sync failed: %s', module)
                    self.import_state[module] = {'status':'error', 'message':str(exc)}
        self.import_ready.set()

    def cycle(self, sync=True):
        if sync:
            self.sync_once()
        scores = self.cached()
        for module in self.modules:
            if self.import_state[module].get('status') == 'error':
                continue
            try:
                samples = self.samples(module)
                if module == 'agentic':
                    self.pools.enqueue(samples)
                if module == 'document_retrieval':
                    self.state[module] = {'phase':'idle', 'message':'Acquisition measurements are up to date.'}
                    continue
                corpus = load_corpus(self.dataset_dir.parent.parent, module)
                with self.connect() as db:
                    completed_corpus = {row[0] for row in db.execute('SELECT key FROM corpus_scores')}
                for sample in samples:
                    if self.stop_event.is_set():
                        return
                    if module in ('summary', 'comprehension'):
                        self.prepare_source_alignment(module, sample)
                        continue
                    self.prepare_coverage(module, sample)
                    sample_corpus = (self.pools.lookup(sample, with_text=True) if module=='agentic' else recorded_corpus(sample, corpus))
                    query = str(sample.get('user_input') or sample.get('question') or '').strip()
                    contexts = sample.get('retrieved_contexts')
                    if not query or not isinstance(contexts, list):
                        continue
                    self.state[module] = {'phase': 'scoring', 'message': 'Processing saved question', 'question': query}
                    for text in contexts[:5]:
                        if not isinstance(text, str) or not text.strip():
                            continue
                        key = score_key(query, text, 'document-window-max-v1' if module=='agentic' else None)
                        if key in scores:
                            continue
                        if module == 'agentic':
                            passages = windows({'retrieved_contexts':[text]})
                            document_scores = self.collection_scores(module, query, {'chunks':{text_id(p['text']):p['text'] for p in passages}}, scores)
                            if document_scores is None:
                                return
                            score = max(document_scores.values())
                        else:
                            score = float(self.scorer(query, text))
                        if not math.isfinite(score):
                            raise ValueError('Embedding model returned a non-finite score')
                        with self.connect() as db:
                            db.execute('INSERT OR REPLACE INTO cosine_scores VALUES (?, ?)', (key, score))
                        scores[key] = score
                    if sample_corpus and sample_corpus.get('chunks') and contexts and all(text_id(text) in sample_corpus['chunks'] for text in contexts if isinstance(text, str)):
                        key = run_key(query, sample_corpus)
                        if key not in completed_corpus:
                            self.state[module] = {'phase': 'scoring', 'message': f"Checking all {len(sample_corpus['chunks'])} indexed passages for Recall", 'question': query}
                            if module == 'agentic':
                                values = {}
                                for identity, text in sample_corpus['chunks'].items():
                                    score_id = score_key(query, text, 'document-window-max-v1')
                                    value = scores.get(score_id)
                                    if value is None:
                                        pieces = windows({'retrieved_contexts':[text]})
                                        similarities = self.collection_scores(module, query, {'chunks':{text_id(p['text']):p['text'] for p in pieces}}, scores)
                                        if similarities is None:
                                            return
                                        value = max(similarities.values())
                                        with self.connect() as db:
                                            db.execute('INSERT OR REPLACE INTO cosine_scores VALUES (?, ?)', (score_id,value))
                                        scores[score_id] = value
                                    values[identity] = value
                            else:
                                values = self.collection_scores(module, query, sample_corpus, scores)
                            if values is None:
                                return
                            with self.connect() as db:
                                db.execute('INSERT OR REPLACE INTO corpus_scores VALUES (?, ?)', (key, json.dumps(values)))
                            completed_corpus.add(key)
                self.state[module] = {'phase': 'idle', 'message': 'Up to date. New work is picked up automatically.',
                                      'updated_at': datetime.now(timezone.utc).isoformat()}
            except Exception as exc:
                log.exception('Automatic retrieval scoring failed: %s', module)
                self.state[module] = {'phase': 'error', 'message': f'Background scoring failed: {type(exc).__name__}: {exc}'}

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        if 'agentic' in self.modules:
            self.pools.start()
        def import_work():
            while not self.stop_event.is_set():
                self.sync_once()
                self.import_wake.wait(self.interval)
                self.import_wake.clear()
        self.import_thread = threading.Thread(target=import_work, name='evaluation-record-importer', daemon=True)
        self.import_thread.start()
        def run():
            self.import_ready.wait()
            while not self.stop_event.is_set():
                try:
                    self.cycle(sync=False)
                except Exception:
                    log.exception('Automatic retrieval cycle failed')
                self.wake_event.wait(self.interval)
                self.wake_event.clear()
        self.thread = threading.Thread(target=run, name='automatic-retrieval', daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.pools.stop()
        self.wake_event.set()
        self.import_wake.set()
        self.import_ready.set()
