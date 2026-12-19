"""Local PDF evidence registry. Stores exact page text, never model output."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(__file__).resolve().parent/'evidence.sqlite'


@contextmanager
def connect(path=DB_PATH):
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, filename TEXT NOT NULL, pages INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id), size INTEGER, mtime INTEGER);
        CREATE TABLE IF NOT EXISTS passages(id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id), page INTEGER NOT NULL, position INTEGER NOT NULL, text TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS passages_document ON passages(document_id,page);
    ''')
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def index_pdfs(root=ROOT, db_path=DB_PATH):
    from pypdf import PdfReader
    folders = [root/'backend'/'Uploads', root/'Legal_QA'/'legal-qa-system'/'backend'/'uploads', root/'indiankanoon-mcp'/'downloads', root/'Legal_Summary'/'backend'/'uploads']
    report = {'files_found': 0, 'indexed': 0, 'cached': 0, 'errors': []}
    with connect(db_path) as db:
        for path in sorted({p.resolve() for folder in folders for p in folder.rglob('*.pdf')}):
            if not path.is_relative_to(root.resolve()): continue
            report['files_found'] += 1
            stat = path.stat()
            cached = db.execute('SELECT * FROM files WHERE path=?', (str(path),)).fetchone()
            if cached and cached['size'] == stat.st_size and cached['mtime'] == stat.st_mtime_ns:
                report['cached'] += 1; continue
            db.execute('SAVEPOINT pdf_file')
            try:
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
                if not db.execute('SELECT 1 FROM documents WHERE id=?', (sha,)).fetchone():
                    pdf = PdfReader(path)
                    pages = [page.extract_text() or '' for page in pdf.pages]
                    if not any(text.strip() for text in pages):
                        raise ValueError('No extractable text. OCR or a text-readable PDF is required.')
                    db.execute('INSERT INTO documents VALUES(?,?,?,?)', (sha,sha,path.name,len(pages)))
                    for page_no, text in enumerate(pages, 1):
                        # Non-overlapping source passages; physical PDF page numbers.
                        for start in range(0, len(text), 1800):
                            excerpt = text[start:start+1800]
                            passage_id = hashlib.sha256(f'{sha}:{page_no}:{start}:{excerpt}'.encode()).hexdigest()
                            db.execute('INSERT INTO passages VALUES(?,?,?,?,?)', (passage_id,sha,page_no,start,excerpt))
                db.execute('INSERT OR REPLACE INTO files VALUES(?,?,?,?)', (str(path),sha,stat.st_size,stat.st_mtime_ns))
                report['indexed'] += 1
                db.execute('RELEASE pdf_file')
            except Exception as error:
                db.execute('ROLLBACK TO pdf_file')
                db.execute('RELEASE pdf_file')
                report['errors'].append({'filename': path.name, 'error': str(error)})
    return report


def documents(db_path=DB_PATH):
    with connect(db_path) as db:
        return [dict(row) for row in db.execute('SELECT d.*,COUNT(p.id) AS passages FROM documents d LEFT JOIN passages p ON p.document_id=d.id WHERE EXISTS(SELECT 1 FROM files f WHERE f.document_id=d.id) GROUP BY d.id ORDER BY d.filename')]


def passages(document_id, query='', limit=30, offset=0, db_path=DB_PATH):
    # Parameterized literal text search, not an AI relevance judgment.
    with connect(db_path) as db:
        rows = db.execute('SELECT * FROM passages WHERE document_id=? ORDER BY page,position', (document_id,)).fetchall()
        filtered = [dict(row) for row in rows if not query or query.casefold() in row['text'].casefold()]
        return {'items': filtered[offset:offset+limit], 'total': len(filtered)}


def selected_passages(ids, db_path=DB_PATH):
    if len(ids) > 100: raise ValueError('Select at most 100 passages.')
    with connect(db_path) as db:
        selected = []
        for passage_id in ids:
            row = db.execute('SELECT p.*,d.filename,d.sha256 FROM passages p JOIN documents d ON d.id=p.document_id WHERE p.id=?', (passage_id,)).fetchone()
            if row is None: raise ValueError('A selected source passage no longer exists. Reload the evidence library.')
            selected.append(dict(row))
        return selected


def original_pdf(document_id, root=ROOT, db_path=DB_PATH):
    with connect(db_path) as db:
        row = db.execute('SELECT f.path,d.sha256 FROM files f JOIN documents d ON f.document_id=d.id WHERE d.id=? LIMIT 1', (document_id,)).fetchone()
        if row is None: raise ValueError('Original PDF is no longer available.')
        path = Path(row['path']).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError('Original PDF is no longer available.')
        if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('PDF changed. Re-index the source library before reviewing.')
        return path


def evidence_matches(sample, db_path=DB_PATH):
    """Locate sufficiently long exact source strings; never label relevance."""
    norm = lambda text: re.sub(r'\s+', '', re.sub(r'\[PAGE\s+\d+\]', '', text)).casefold()
    contexts = [norm(text) for text in sample.get('retrieved_contexts', []) if isinstance(text,str)]
    probes = [text[:160] for text in contexts if len(text) >= 160]
    if not probes: return []
    matches = []
    with connect(db_path) as db:
        for doc in db.execute('SELECT * FROM documents'):
            pages = db.execute('SELECT page,text FROM passages WHERE document_id=? ORDER BY page,position', (doc['id'],)).fetchall()
            joined = norm(''.join(row['text'] for row in pages))
            if any(probe in joined for probe in probes):
                matches.append({'document_id': doc['id'], 'filename': doc['filename'], 'match_method': 'exact_saved_passage_text'})
    return matches


def qa_candidates(root=ROOT):
    try:
        from .capture import bind_ids
    except ImportError:
        from capture import bind_ids
    path = root/'Legal_QA'/'legal-qa-system'/'backend'/'cases_metadata.json'
    if not path.exists(): return []
    data = json.loads(path.read_text(encoding='utf-8'))
    items = []
    for chunk in data.get('chunks', []):
        if not chunk.get('text'): continue
        record = bind_ids([{'case_name': chunk.get('case_name',''), 'chunk': chunk['text']}])[0]
        items.append({'id': record['chunk_id'], 'text': chunk['text'], 'case_name': chunk.get('case_name',''),
                      'source_filename': chunk.get('source_filename'), 'page_refs': re.findall(r'\[PAGE (\d+)\]', chunk['text'])})
    return list({item['id']: item for item in items}.values())
