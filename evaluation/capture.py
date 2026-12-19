"""Lightweight evaluation telemetry. Never runs a model or evaluates a request."""
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from functools import wraps
from contextvars import ContextVar
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
_RUN = ContextVar('evaluation_retrieval_run', default=None)


@contextmanager
def retrieval_run(run_id, question_id=None):
    token = _RUN.set({'run_id':str(run_id), 'question_id':question_id})
    try:
        yield
    finally:
        _RUN.reset(token)


def record(module, sample):
    try:
        folder = ROOT/'records'/module
        folder.mkdir(parents=True, exist_ok=True)
        sample = {**sample, 'captured_at': datetime.now(timezone.utc).isoformat()}
        path = folder/f'{uuid.uuid4().hex}.json'
        path.write_text(json.dumps(sample, ensure_ascii=False), encoding='utf-8')
    except (OSError, TypeError, ValueError):
        pass  # Telemetry failure must not fail a user's request.


def bind_ids(results):
    for item in results:
        text = item.get('chunk') or item.get('text') or item.get('snippet') or ''
        source = item.get('case_name') or item.get('case') or item.get('file_hash') or item.get('url') or item.get('filename') or item.get('case_id') or ''
        item['chunk_id'] = item.get('chunk_id') or hashlib.sha256(f'{source}\n{text}'.encode()).hexdigest()
    return results


def local_collection(metadata, snippet_length=300):
    return {'complete': True, 'name':'Recorded local document index', 'items':[
        {'id':str(key), 'text':row['text'][:snippet_length]+'...'} for key, row in list(metadata.items())
        if isinstance(row.get('text'), str) and row['text'].strip()]}


def timed_retrieval(module, config=None, collection_provider=None):
    def decorate(function):
        @wraps(function)
        def wrapped(query, *args, **kwargs):
            started = time.perf_counter()
            output = function(query, *args, **kwargs)
            results = output[0] if isinstance(output, tuple) else output
            bind_ids(results)
            elapsed = (time.perf_counter()-started)*1000
            collection = {}
            if collection_provider:
                try:
                    collection = {'retrieval_collection': collection_provider()}
                except Exception:
                    pass  # Snapshot capture must not break retrieval.
            record(module, {'id': f'search_{uuid.uuid4().hex}', 'record_kind':'retrieval', **(_RUN.get() or {}), 'user_input': query, 'retrieval_recorded': True, **collection, 'retrieved_ids': [r['chunk_id'] for r in results],
                            'retrieved_contexts': [r.get('chunk') or r.get('text') or r.get('snippet') or '' for r in results],
                            'retrieved_items': results, 'retrieval_latency_ms': elapsed,
                            'metadata': {'reference_type': 'missing', 'retrieval_config': {'function': function.__name__, 'kwargs': kwargs, **(config or {})}}})
            return output
        return wrapped
    return decorate
