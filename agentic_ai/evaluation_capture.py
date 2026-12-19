"""Store actual candidate evidence separately from lightweight workflow history."""
import hashlib
import sqlite3
import zlib
from pathlib import Path

EVIDENCE_DB = Path(__file__).resolve().parent/'runtime'/'evaluation_evidence.sqlite'


def record_candidates(candidates, selected, origin, latency_ms, reliable=True, search_query='', allowed_domains=None):
    EVIDENCE_DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(EVIDENCE_DB, timeout=5)
    rows = []
    selected_text = '\n'.join((selected or {}).get('pages', []))
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, content BLOB NOT NULL)')
            for doc in candidates:
                text = '\n'.join(doc.get('pages', []))
                if not text.strip():
                    continue
                identity = hashlib.sha256(text.encode('utf-8')).hexdigest()
                if any(row['id'] == identity for row in rows):
                    continue
                db.execute('INSERT OR IGNORE INTO documents VALUES (?, ?)', (identity, zlib.compress(text.encode('utf-8'))))
                rows.append({'id':identity, 'rank':len(rows)+1, 'source':doc.get('source', {}), 'selected':bool(selected_text and text == selected_text)})
    finally:
        db.close()
    result = {'version':1, 'unit':'candidate_document', 'route':origin, 'retrieval_recorded':bool(reliable),
              'retrieval_latency_ms':latency_ms, 'candidate_documents':rows}
    if rows and search_query:
        from evaluation.agentic_pools import signatures
        result['pool_request'] = {'route':origin, 'query':search_query, 'seeds':rows,
            'signatures':signatures(EVIDENCE_DB.parents[2]) if origin=='vector_db' else None,
            'allowed_domains':allowed_domains}
    return result


def read_document(identity, root):
    path = Path(root)/'agentic_ai/runtime/evaluation_evidence.sqlite'
    if not path.exists():
        return None
    db = sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True, timeout=5)
    try:
        row = db.execute('SELECT content FROM documents WHERE id=?', (identity,)).fetchone()
        return zlib.decompress(row[0]).decode('utf-8') if row else None
    finally:
        db.close()
