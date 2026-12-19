"""Versioned, explicitly reviewed benchmarks built from real saved outputs.

SQLite transactions isolate drafts from immutable versions and evaluation runs.
Reviewer names are attributed declarations, not authenticated identities.
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from .benchmark_integrity import digest
    from .quality_metrics import catalog, RETRIEVAL, GENERATION, normalize
    from .deterministic_eval import run as score_run, write_json
except ImportError:
    from benchmark_integrity import digest
    from quality_metrics import catalog, RETRIEVAL, GENERATION, normalize
    from deterministic_eval import run as score_run, write_json

DB_PATH = Path(__file__).with_name('benchmarks.sqlite')
KINDS = {'retrieval': 'Retrieval quality', 'generation': 'Generation quality',
         'performance': 'Performance', 'acquisition': 'Document acquisition', 'workflow': 'Workflow quality'}


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection(path=DB_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS benchmarks(id TEXT PRIMARY KEY,module TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,benchmark_id TEXT NOT NULL,number INTEGER NOT NULL,payload TEXT NOT NULL,UNIQUE(benchmark_id,number));
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,version_id TEXT NOT NULL,payload TEXT NOT NULL);
        ''')
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    finally:
        db.close()


def decode(row):
    if row is None:
        raise ValueError('Benchmark or version not found.')
    return json.loads(row['payload'])


def reviewed(query, kind):
    """Return agreed judgments and explicit unresolved items; never infer grades."""
    reviews = [review for review in query['reviews'].values() if review.get('submitted')]
    final, conflicts = {}, []
    if kind == 'retrieval':
        for candidate in query['candidates']:
            key = candidate['id']
            values = [review['grades'].get(key) for review in reviews]
            resolution = query['resolutions'].get(key)
            if values and None not in values and len(set(values)) == 1:
                final[key] = values[0]
            elif len(values) >= 2 and resolution:
                final[key] = resolution['grade']
            else:
                conflicts.append(key)
    elif kind == 'generation':
        values = [review['reference'].strip() for review in reviews]
        resolution = query['resolutions'].get('reference')
        if values and len({normalize(value) for value in values}) == 1:
            final['reference'] = values[0]
        elif len(values) >= 2 and resolution:
            final['reference'] = resolution['reference']
        else:
            conflicts.append('reference')
    return {'submitted_reviews': len(reviews), 'final': final, 'unresolved': conflicts}


def summary(data):
    statuses = [reviewed(query, data['kind']) for query in data['queries']]
    return {key: data[key] for key in ('id','module','kind','name','status','revision','created_at','updated_at')} | {
        'questions': len(data['queries']), 'candidates': sum(len(q['candidates']) for q in data['queries']),
        'ready_questions': sum(not status['unresolved'] and (data['kind'] not in ('retrieval','generation') or status['submitted_reviews'] >= 1) for status in statuses),
        'latest_version': data.get('latest_version')}


def list_benchmarks(module, db_path=DB_PATH):
    with connection(db_path) as db:
        return [summary(decode(row)) for row in db.execute('SELECT payload FROM benchmarks WHERE module=? ORDER BY rowid DESC', (module,))]


def read(benchmark_id, db_path=DB_PATH):
    with connection(db_path) as db:
        return decode(db.execute('SELECT payload FROM benchmarks WHERE id=?', (benchmark_id,)).fetchone())


def public(data, reviewer='', reveal=False):
    """Blind review responses omit other reviewers' grades until resolution mode."""
    data = deepcopy(data)
    for query in data['queries']:
        state = reviewed(query, data['kind'])
        query['review_status'] = {key: value for key, value in state.items() if key != 'final'}
        query['reviewers'] = [{'name': review['reviewer'], 'submitted': review.get('submitted', False)} for review in query['reviews'].values()]
        if not reveal or state['submitted_reviews'] < 2:
            query['reviews'] = {key: value for key, value in query['reviews'].items() if key == reviewer.strip().casefold()}
            query['resolutions'] = {}
            if data['kind'] == 'retrieval':
                query['candidates'].sort(key=lambda candidate: digest(candidate['id']))
                query['samples'] = [{'id': sample['id']} for sample in query['samples']]
        # Existing annotations must not leak into an independent grading screen.
        if data['kind'] == 'retrieval':
            for sample in query['samples']:
                sample.pop('relevance_labels', None)
        if data['kind'] == 'generation':
            for sample in query['samples']:
                sample.pop('reference', None)
    return data


def add_samples(data, sample_ids, samples):
    available = {str(sample['id']): sample for sample in samples}
    if not sample_ids or set(sample_ids) - set(available):
        raise ValueError('Select existing saved outputs. Sync the workspace if an output is missing.')
    by_question = {query['id']: query for query in data['queries']}
    for sample_id in dict.fromkeys(sample_ids):
        sample = deepcopy(available[sample_id])
        if not str(sample.get('user_input', '')).strip():
            raise ValueError(f'{sample_id}: saved output has no question or task description.')
        if data.get('module') == 'agentic' and sample.get('benchmark_eligible') is False:
            raise ValueError(f"{sample_id}: {sample.get('eligibility_reason') or 'Approve a verified Agentic workflow before benchmarking.'}")
        if data['kind'] == 'retrieval' and not isinstance(sample.get('retrieved_ids'), list):
            raise ValueError(f'{sample_id}: no saved ranking. Run a search and sync it, or recover the historical ranking first.')
        qid = digest(normalize(sample['user_input']))[:24]
        query = by_question.setdefault(qid, {'id': qid, 'question': sample['user_input'], 'samples': [], 'candidates': [], 'reviews': {}, 'resolutions': {}})
        if any(str(saved['id']) == sample_id for saved in query['samples']):
            continue
        sample.pop('scores', None); sample.pop('errors', None)
        query['samples'].append(sample)
        if data['kind'] == 'retrieval':
            ranked = sample['retrieved_ids']
            if len(ranked) != len(set(ranked)) or any(not isinstance(key, str) or not key for key in ranked):
                raise ValueError('Saved rankings must contain unique non-empty IDs.')
            for index, key in enumerate(ranked):
                if not any(item['id'] == key for item in query['candidates']):
                    contexts = sample.get('retrieved_contexts') or []
                    query['candidates'].append({'id': key, 'text': contexts[index] if index < len(contexts) else '', 'source': 'saved retrieval result', 'sample_id': sample_id})
        for review in query['reviews'].values():
            review['submitted'] = False
        query['resolutions'] = {}
    data['queries'] = list(by_question.values())


def create(module, name, kind, sample_ids, samples, db_path=DB_PATH):
    if kind not in KINDS or not any(metric['category'] == KINDS[kind] for metric in catalog(module)):
        raise ValueError('This evaluation type is unavailable for this module.')
    if not name.strip() or len(name.strip()) > 160:
        raise ValueError('Enter a benchmark name of 1–160 characters.')
    data = {'id': uuid.uuid4().hex, 'module': module, 'kind': kind, 'name': name.strip(), 'status': 'draft',
            'revision': 1, 'created_at': now(), 'updated_at': now(), 'queries': [], 'events': []}
    add_samples(data, sample_ids, samples)
    with connection(db_path) as db:
        db.execute('INSERT INTO benchmarks VALUES(?,?,?)', (data['id'], module, json.dumps(data)))
    return data


def mutate(benchmark_id, revision, action, payload, samples=(), pool=(), db_path=DB_PATH):
    with connection(db_path) as db:
        data = decode(db.execute('SELECT payload FROM benchmarks WHERE id=?', (benchmark_id,)).fetchone())
        if data['revision'] != revision:
            raise ValueError('Draft changed in another window. Reload before saving.')
        if action == 'fork':
            if data['status'] != 'frozen': raise ValueError('Only a frozen benchmark needs a new draft version.')
            data['status'] = 'draft'
        else:
            if data['status'] != 'draft': raise ValueError('This version is frozen. Create the next draft to make changes.')
            if action == 'add_samples':
                add_samples(data, payload.get('sample_ids', []), samples)
            elif action in ('review','resolve','pool'):
                query = next((query for query in data['queries'] if query['id'] == payload.get('question_id')), None)
                if query is None: raise ValueError('Select a benchmark question.')
                if action == 'pool':
                    if data['kind'] != 'retrieval': raise ValueError('Candidate pools apply to retrieval benchmarks.')
                    present = {item['id'] for item in query['candidates']}
                    for item in pool:
                        if item['id'] not in present:
                            query['candidates'].append({'id': item['id'], 'text': item['text'], 'source': item.get('case_name', 'current index')})
                            present.add(item['id'])
                    if len(present) > 5000: raise ValueError('Limit a question review pool to 5,000 candidates.')
                    for review in query['reviews'].values(): review['submitted'] = False
                    query['resolutions'] = {}
                    query['pool_fingerprint'] = digest(pool)
                else:
                    reviewer = payload.get('reviewer', '').strip()
                    if not reviewer or len(reviewer) > 120: raise ValueError('Enter your reviewer name (up to 120 characters).')
                    if data['kind'] not in ('retrieval','generation'): raise ValueError('Recorded operational measurements do not need relevance or reference annotations.')
                    if action == 'review':
                        grades = payload.get('grades') or {}
                        candidate_ids = {item['id'] for item in query['candidates']}
                        if any(type(value) is not int or value not in range(4) for value in grades.values()) or set(grades)-candidate_ids:
                            raise ValueError('Use integer grades 0–3 for candidates in this question only.')
                        reference = payload.get('reference', '').strip()
                        submit = bool(payload.get('submit'))
                        if submit and data['kind'] == 'retrieval' and (not candidate_ids or set(grades) != candidate_ids):
                            raise ValueError('Grade every candidate in this review pool before submitting. You can save an incomplete draft.')
                        if submit and data['kind'] == 'generation' and not reference:
                            raise ValueError('Provide a source-checked reference before submitting.')
                        query['reviews'][reviewer.casefold()] = {'reviewer': reviewer, 'grades': grades, 'reference': reference,
                            'note': payload.get('note','').strip(), 'submitted': submit, 'updated_at': now()}
                        query['resolutions'] = {}
                    else:
                        state = reviewed(query, data['kind'])
                        if state['submitted_reviews'] < 2: raise ValueError('Two independently submitted reviews are required before resolving disagreements.')
                        key = payload.get('candidate_id') if data['kind'] == 'retrieval' else 'reference'
                        if key not in state['unresolved']: raise ValueError('Select an unresolved disagreement.')
                        note = payload.get('note','').strip()
                        if not note: raise ValueError('Record why this final judgment was chosen.')
                        resolution = {'reviewer': reviewer, 'reason': note, 'resolved_at': now()}
                        if data['kind'] == 'retrieval':
                            value = payload.get('grade')
                            if type(value) is not int or value not in range(4): raise ValueError('Select a final grade from 0 to 3.')
                            resolution['grade'] = value
                        else:
                            reference = payload.get('reference','').strip()
                            if not reference: raise ValueError('Provide the final agreed reference.')
                            resolution['reference'] = reference
                        query['resolutions'][key] = resolution
            elif action == 'freeze':
                if not payload.get('confirmed'): raise ValueError('Confirm that the selected evidence and review pool have been checked.')
                if not payload.get('note','').strip(): raise ValueError('Describe the corpus, pooling method and scope of this benchmark.')
                for query in data['queries']:
                    status = reviewed(query, data['kind'])
                    if status['unresolved'] or (data['kind'] in ('retrieval','generation') and status['submitted_reviews'] < 1):
                        raise ValueError('Submit one complete review for every question before freezing.')
                number = db.execute('SELECT COALESCE(MAX(number),0)+1 FROM versions WHERE benchmark_id=?', (benchmark_id,)).fetchone()[0]
                data['status'] = 'frozen'
                data['latest_version'] = {'id': uuid.uuid4().hex, 'number': number, 'frozen_at': now()}
                data['scope_note'] = payload['note'].strip()
                frozen = deepcopy(data)
                frozen['fingerprint'] = digest(frozen)
                db.execute('INSERT INTO versions VALUES(?,?,?,?)', (data['latest_version']['id'], benchmark_id, number, json.dumps(frozen)))
            else:
                raise ValueError('Unknown benchmark action.')
        data['revision'] += 1; data['updated_at'] = now()
        data['events'].append({'action': action, 'reviewer': payload.get('reviewer'), 'question_id': payload.get('question_id'), 'at': now()})
        db.execute('UPDATE benchmarks SET payload=? WHERE id=?', (json.dumps(data), benchmark_id))
    return data


def versions(benchmark_id, db_path=DB_PATH):
    with connection(db_path) as db:
        return [decode(row) for row in db.execute('SELECT payload FROM versions WHERE benchmark_id=? ORDER BY number DESC', (benchmark_id,))]


def evaluate(version_id, metrics, source='frozen', sample_choices=None, saved_samples=(), db_path=DB_PATH):
    with connection(db_path) as db:
        version = decode(db.execute('SELECT payload FROM versions WHERE id=?', (version_id,)).fetchone())
    allowed = {row['id'] for row in catalog(version['module']) if row['category'] == KINDS[version['kind']]}
    if not metrics or not set(metrics) <= allowed: raise ValueError('Select applicable local metrics for this benchmark type.')
    if source not in ('frozen','saved'): raise ValueError('Choose frozen outputs or selected saved outputs.')
    samples, configs = [], []
    for query in version['queries']:
        if source == 'saved':
            sample_id = (sample_choices or {}).get(query['id'])
            selected = next((sample for sample in saved_samples if str(sample['id']) == sample_id and normalize(sample.get('user_input','')) == normalize(query['question'])), None)
            if selected is None: raise ValueError('Select a matching saved output for every benchmark question.')
        else:
            selected = query['samples'][0]
        sample = deepcopy(selected)
        sample['id'] = query['id']
        judgments = reviewed(query, version['kind'])['final']
        if version['kind'] == 'retrieval':
            # A changed chunk must receive a new ID; unknown results are never negatives.
            missing = set(sample.get('retrieved_ids', [])[:5])-set(judgments)
            if missing: raise ValueError(f'{query["question"][:70]}: {len(missing)} top-five results are unjudged. Add them to the next draft and review before comparison.')
            sample.update(relevance_labels=judgments, judgments_complete=True)
        elif version['kind'] == 'generation':
            sample['reference'] = judgments['reference']
        samples.append(sample)
        configs.append({'question_id': query['id'], 'sample_id': selected['id'], 'captured_at': selected.get('captured_at'),
                        'retrieval_config': selected.get('metadata',{}).get('retrieval_config'), 'ranking_sha256': digest(selected.get('retrieved_ids'))})
    # Reuse the existing scoring worker in an isolated scratch directory. This leaves
    # normal module datasets/results untouched and makes no retrieval/model calls.
    with TemporaryDirectory(prefix='legal_benchmark_') as temporary:
        root = Path(temporary)
        write_json(root/'datasets'/f'{version["module"]}.json', {'samples': samples, 'metadata': {'reference_type': 'expert_reviewed_benchmark'}})
        result = score_run(version['module'], metrics, root=root)
    if any(result['metadata']['valid_sample_counts'].get(metric, 0) != len(samples) for metric in metrics):
        raise ValueError('Some selected metrics lack valid inputs: '+'; '.join(result['metadata']['metric_failures'])[:1400])
    result['metadata'].update(benchmark_id=version['id'], benchmark_name=version['name'], benchmark_version=version['latest_version']['number'],
                              benchmark_fingerprint=version['fingerprint'], version_id=version_id, output_source=source, configurations=configs,
                              recall_scope='Known relevant items in this frozen judged pool; not exhaustive corpus recall.', scope_note=version['scope_note'])
    result['notes'] += ['Reviewer identities are self-declared; the application does not authenticate reviewer credentials.',
                        'This run scores saved outputs. It does not execute a new retrieval configuration.']
    with connection(db_path) as db:
        db.execute('INSERT INTO runs VALUES(?,?,?)', (result['metadata']['run_id'], version_id, json.dumps(result)))
    return result


def runs(benchmark_id, db_path=DB_PATH):
    with connection(db_path) as db:
        return [decode(row) for row in db.execute('SELECT r.payload FROM runs r JOIN versions v ON r.version_id=v.id WHERE v.benchmark_id=? ORDER BY r.rowid DESC', (benchmark_id,))]
