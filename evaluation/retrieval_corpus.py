"""Versioned local retrieval universes. Never substitute a top-K result pool."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path


def text_id(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


@lru_cache(maxsize=8)
def _read(root, module, signature):
    root = Path(root)
    if module == 'legal_qa':
        path = root/'Legal_QA/legal-qa-system/backend/cases_metadata.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        texts = [chunk.get('text', '') for chunk in data.get('chunks', [])]
        name = 'Legal QA indexed chunk collection'
    else:
        from workspace_samples import research_candidates
        texts = [row['text'][:300]+'...' for row in research_candidates(root)]
        name = 'Document Reference local indexed document collection'
    # Identical stored passages count once in both numerator and denominator.
    chunks = {text_id(text): text for text in texts if isinstance(text, str) and text.strip()}
    version = hashlib.sha256(json.dumps(sorted(chunks), separators=(',', ':')).encode()).hexdigest()
    return {'version': version, 'name': name, 'unit': 'unique saved passage text', 'chunks': chunks}


def load_corpus(root, module):
    paths = {'legal_qa': 'Legal_QA/legal-qa-system/backend/cases_metadata.json',
             'research': 'rbackend/vector_metadata.json'}
    if module not in paths:
        return None
    path = Path(root)/paths[module]
    if not path.exists():
        return None
    stat = path.stat()
    return _read(str(root), module, (stat.st_mtime_ns, stat.st_size))


def run_key(query, corpus):
    from cosine_metrics import MODEL
    parts = [MODEL, query, corpus['version']]
    if corpus.get('method'):
        parts.append(corpus['method'])
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def recorded_corpus(sample, fallback):
    snapshot = sample.get('retrieval_collection')
    if not isinstance(snapshot, dict) or snapshot.get('complete') is not True or not isinstance(snapshot.get('items'), list):
        return fallback
    chunks = {text_id(item['text']):item['text'] for item in snapshot['items']
              if isinstance(item, dict) and isinstance(item.get('text'), str) and item['text'].strip()}
    version = hashlib.sha256(json.dumps(sorted(chunks), separators=(',', ':')).encode()).hexdigest()
    return {'version':version, 'name':snapshot.get('name', 'Recorded local collection'), 'unit':'unique saved passage text', 'chunks':chunks}
