"""
evaluation/api.py
────────────────
FastAPI micro-service on port 8005.
Serves evaluation results and allows triggering evaluation runs.

Start:
    python -m uvicorn evaluation.api:app --port 8005 --reload
OR (from project root):
    venv\\Scripts\\python.exe -m uvicorn evaluation.api:app --port 8005
"""
from __future__ import annotations
import json
import hashlib
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field, StrictInt

# ── path setup ────────────────────────────────────────────────
EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR))
from config import RESULT_DIR, DATASET_DIR, RAGAS_VERSION, JUDGE_MODEL, SAMPLE_LIMIT
from event_logger import event_counts, read_events
from config import EVAL_PORT  # noqa: F401 (imported for reference)
from benchmark_integrity import audit_dataset, digest
from quality_metrics import catalog as local_catalog, RETRIEVAL, GENERATION, LOCAL_METRICS, ACQUISITION, measured, validate_retrieval

app = FastAPI(
    title="Legal System Evaluation API",
    description="Ragas evaluation results and job runner for the Judicial Insight Engine",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MODULES = ["legal_qa", "research", "summary", "comprehension", "document_retrieval", "agentic"]
LEGACY_MODULES = ['legal_qa', 'research', 'summary', 'comprehension']
_running_jobs: dict[str, dict] = {}
_PYTHON = sys.executable  # use same venv python


# Reviewed benchmark workspace. Existing module evaluation endpoints remain available.
from benchmarks import create as create_benchmark, read as read_benchmark, public as public_benchmark, list_benchmarks, mutate as mutate_benchmark, versions as benchmark_versions, evaluate as evaluate_benchmark, runs as reviewed_runs


class BenchmarkCreate(BaseModel):
    module: str
    kind: str
    name: str = Field(min_length=1, max_length=160)
    sample_ids: list[str] = Field(min_length=1, max_length=500)


class BenchmarkUpdate(BaseModel):
    revision: int
    action: str
    question_id: Optional[str] = None
    sample_ids: list[str] = Field(default_factory=list, max_length=500)
    reviewer: str = Field(default='', max_length=120)
    grades: dict[str, StrictInt] = Field(default_factory=dict)
    reference: str = Field(default='', max_length=300000)
    note: str = Field(default='', max_length=8000)
    submit: bool = False
    candidate_id: Optional[str] = None
    grade: Optional[StrictInt] = None
    confirmed: bool = False


class ReviewedBenchmarkRun(BaseModel):
    metrics: list[str] = Field(min_length=1)
    source: str = 'frozen'
    sample_choices: dict[str, str] = Field(default_factory=dict)


def _benchmark_saved(module):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    path = DATASET_DIR/f'{module}.json'
    return json.loads(path.read_text(encoding='utf-8')).get('samples', []) if path.exists() else []


def _benchmark_error(error):
    message = str(error)
    return HTTPException(409 if 'another window' in message else 422, message)


@app.get('/api/eval/benchmarks/saved/{module}')
def benchmark_saved_outputs(module: str):
    samples = _benchmark_saved(module)
    return {'samples': [{'id': str(sample['id']), 'question': sample.get('user_input',''), 'field': sample.get('field'),
                         'captured_at': sample.get('captured_at'), 'ranking_available': isinstance(sample.get('retrieved_ids'), list),
                         'result_count': len(sample.get('retrieved_ids') or []), 'reference_available': bool(sample.get('reference')),
                         'configuration': sample.get('metadata',{}).get('retrieval_config'),
                         'workflow_status': sample.get('workflow_status'), 'source_origin': sample.get('source_origin'),
                         'source_name': sample.get('source_name'), 'source_url': sample.get('source_url'),
                         'benchmark_eligible': sample.get('benchmark_eligible', True),
                         'eligibility_reason': sample.get('eligibility_reason', '')} for sample in samples]}


@app.get('/api/eval/benchmarks')
def reviewed_benchmarks(module: str):
    _benchmark_saved(module)
    return {'benchmarks': list_benchmarks(module)}


@app.post('/api/eval/benchmarks')
def new_reviewed_benchmark(request: BenchmarkCreate):
    try:
        data = create_benchmark(request.module, request.name, request.kind, request.sample_ids, _benchmark_saved(request.module))
        return public_benchmark(data)
    except ValueError as error:
        raise _benchmark_error(error)


@app.get('/api/eval/benchmarks/{benchmark_id}')
def reviewed_benchmark(benchmark_id: str, reviewer: str = '', reveal: bool = False):
    try:
        return public_benchmark(read_benchmark(benchmark_id), reviewer, reveal)
    except ValueError as error:
        raise _benchmark_error(error)


@app.post('/api/eval/benchmarks/{benchmark_id}/actions')
def update_reviewed_benchmark(benchmark_id: str, request: BenchmarkUpdate):
    try:
        data = read_benchmark(benchmark_id)
        pool = []
        if request.action == 'pool':
            if data['module'] == 'legal_qa':
                from pdf_evidence import qa_candidates
                pool = qa_candidates()
            elif data['module'] == 'research':
                from workspace_samples import research_candidates
                pool = research_candidates(EVAL_DIR.parent)
            else:
                raise ValueError('Current-index pooling is available for QA and Document Reference retrieval.')
        updated = mutate_benchmark(benchmark_id, request.revision, request.action, request.model_dump(), _benchmark_saved(data['module']), pool)
        return public_benchmark(updated, request.reviewer)
    except ValueError as error:
        raise _benchmark_error(error)


@app.get('/api/eval/benchmarks/{benchmark_id}/versions')
def reviewed_versions(benchmark_id: str):
    return {'versions': [{'id': version['latest_version']['id'], 'number': version['latest_version']['number'],
                          'fingerprint': version['fingerprint'], 'frozen_at': version['latest_version']['frozen_at'],
                          'questions': len(version['queries'])} for version in benchmark_versions(benchmark_id)]}


@app.get('/api/eval/benchmarks/{benchmark_id}/export')
def export_reviewed_benchmark(benchmark_id: str):
    return JSONResponse({'versions': benchmark_versions(benchmark_id)}, headers={'Content-Disposition': 'attachment; filename="reviewed-benchmark.json"'})


@app.get('/api/eval/benchmarks/{benchmark_id}/runs')
def reviewed_benchmark_results(benchmark_id: str):
    return {'runs': [{key: value for key, value in run.items() if key != 'samples'} for run in reviewed_runs(benchmark_id)]}


@app.get('/api/eval/benchmarks/versions/{version_id}')
def reviewed_frozen_version(version_id: str):
    from benchmarks import connection, decode
    try:
        with connection() as db:
            data = decode(db.execute('SELECT payload FROM versions WHERE id=?', (version_id,)).fetchone())
        return public_benchmark(data)
    except ValueError as error:
        raise _benchmark_error(error)


@app.post('/api/eval/benchmarks/versions/{version_id}/evaluate')
def run_reviewed_benchmark(version_id: str, request: ReviewedBenchmarkRun):
    from benchmarks import connection, decode
    try:
        with connection() as db:
            version = decode(db.execute('SELECT payload FROM versions WHERE id=?', (version_id,)).fetchone())
        return evaluate_benchmark(version_id, request.metrics, request.source, request.sample_choices, _benchmark_saved(version['module']))
    except ValueError as error:
        raise _benchmark_error(error)


class EvaluationRunRequest(BaseModel):
    metrics: list[str] = Field(default_factory=list)
    target: str = "benchmark"
    sample_ids: list[str] = Field(default_factory=list)
    force: bool = False


# ─────────────────────────────────────────────
# Health
# ─────────────────────────────────────────────

@app.get("/api/eval/health")
def health():
    return {
        "status": "ok",
        "ragas_version": RAGAS_VERSION,
        "judge_model": JUDGE_MODEL,
        "sample_limit": SAMPLE_LIMIT,
        "result_dir": str(RESULT_DIR),
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


@app.get('/api/eval/benchmark-audit/{module}')
def benchmark_audit(module: str):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    path = DATASET_DIR / f'{module}.json'
    if not path.exists():
        return {'valid': False, 'n_samples': 0, 'rejected': [], 'message': 'Build the benchmark dataset first.'}
    return audit_dataset(json.loads(path.read_text(encoding='utf-8')))


@app.get('/api/eval/runs/{module}')
def benchmark_runs(module: str):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    directory = RESULT_DIR / 'runs' / module
    runs = []
    for path in sorted(directory.glob('*.json'), key=lambda item: item.stat().st_mtime, reverse=True)[:100]:
        data = json.loads(path.read_text(encoding='utf-8'))
        runs.append({'metadata': data.get('metadata', {}), 'aggregate': data.get('aggregate', {}), 'notes': data.get('notes', [])})
    return {'runs': runs}


# ─────────────────────────────────────────────
# Results endpoints
# ─────────────────────────────────────────────

def _read_result(module: str) -> Optional[dict]:
    path = RESULT_DIR / f"{module}.json"
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save_progress(module: str, payload: dict) -> None:
    directory = RESULT_DIR / "_progress"
    directory.mkdir(exist_ok=True)
    path = directory / f"{module}.json"
    payload = {**payload, "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


@app.get("/api/eval/results")
def all_results():
    """Return aggregated scores for all modules (for dashboard overview)."""
    out = {}
    for mod in MODULES:
        data = _read_result(mod)
        if data:
            out[mod] = {
                "module": mod,
                "metadata": data.get("metadata", {}),
                "aggregate": data.get("aggregate", {}),
                "notes": data.get("notes", []),
                "n_samples": data.get("metadata", {}).get("n_samples", 0),
                "run_timestamp": data.get("metadata", {}).get("run_timestamp"),
            }
        else:
            out[mod] = None
    return out


@app.get("/api/eval/results/{module}")
def module_result(module: str, summary: bool = False):
    """Return full result (including all samples) for a single module."""
    if module not in MODULES:
        raise HTTPException(status_code=404, detail=f"Unknown module: {module}")
    data = _read_result(module)
    if not data:
        raise HTTPException(
            status_code=404,
            detail=f"No results for '{module}'. Run evaluation first.",
        )
    return {key: value for key, value in data.items() if key != 'samples'} if summary else data


@app.get("/api/eval/results/{module}/samples")
def module_samples(module: str, flag: Optional[str] = None, limit: int = 100):
    """Return individual samples, optionally filtered by flag ('ok' or 'low')."""
    if module not in MODULES:
        raise HTTPException(status_code=404, detail=f"Unknown module: {module}")
    data = _read_result(module)
    if not data:
        raise HTTPException(status_code=404, detail=f"No results for '{module}'.")
    samples = data.get("samples", [])
    if flag:
        samples = [s for s in samples if s.get("flag") == flag]
    return {"samples": samples[:limit], "total": len(data.get("samples", []))}


@app.get("/api/eval/status")
def eval_status():
    """Return which modules have datasets and results ready."""
    status = {}
    for mod in MODULES:
        has_dataset = (DATASET_DIR / f"{mod}.json").exists()
        has_result = (RESULT_DIR / f"{mod}.json").exists()
        job = _running_jobs.get(mod)
        progress_path = RESULT_DIR / "_progress" / f"{mod}.json"
        progress = None
        if progress_path.exists():
            try:
                progress = json.loads(progress_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                progress = None
        status[mod] = {
            "has_dataset": has_dataset,
            "has_result": has_result,
            "job": job,
            "progress": progress,
        }
    return status


@app.get("/api/eval/progress/{module}")
def evaluation_progress(module: str):
    if module not in MODULES:
        raise HTTPException(status_code=404, detail=f"Unknown module: {module}")
    path = RESULT_DIR / "_progress" / f"{module}.json"
    if not path.exists():
        return {"module": module, "status": "idle", "phase": "idle", "completed": [], "failed": []}
    try:
        return {"module": module, **json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"module": module, "status": "unknown", "phase": "unknown", "completed": [], "failed": []}


def _sample_availability(sample: dict) -> dict[str, bool]:
    try:
        validate_retrieval(sample)
        retrieval_ready = True
    except ValueError:
        retrieval_ready = False
    try:
        validate_retrieval(sample, ['precision_at_5'])
        rank_ready = True
    except ValueError:
        rank_ready = False
    extra = {}
    for metric in ACQUISITION:
        try:
            measured(sample, metric)
            extra[metric] = True
        except ValueError:
            extra[metric] = False
    return {
        **extra,
        'retrieval_rank_labels': rank_ready,
        'retrieval_timing': isinstance(sample.get('retrieval_latency_ms'), (float,int)),
        'execution_steps': bool(sample.get('execution_steps')),
        'retrieval_annotations': retrieval_ready,
        "question": bool(sample.get("user_input")),
        "response": isinstance(sample.get("response"), str),
        "contexts": bool(sample.get("retrieved_contexts")),
        "reference": bool(sample.get("reference")),
        "relevance_labels": bool(sample.get("relevance_labels")),
        "latency": sample.get("latency_ms") is not None,
    }


@app.get("/api/eval/targets/{module}")
def evaluation_targets(module: str, kind: Optional[str] = None):
    if module not in MODULES:
        raise HTTPException(status_code=404, detail=f"Unknown module: {module}")
    path = DATASET_DIR / f"{module}.json"
    if not path.exists():
        return {"module": module, "samples": [], "latest_id": None, "benchmark_availability": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = data.get("samples", [])
    if kind == 'generation':
        samples = [sample for sample in samples if isinstance(sample.get('response'), str)]
    elif kind == 'performance':
        samples = [sample for sample in samples if isinstance(sample.get('retrieval_latency_ms'), (int,float))]
    elif kind == 'workflow':
        samples = [sample for sample in samples if sample.get('execution_steps')]
    elif kind == 'acquisition':
        samples = [sample for sample in samples if sample.get('acquisition')]
    items = [{
        "id": str(sample.get("id", index)),
        "label": (sample.get("user_input") or sample.get("field") or f"Sample {index + 1}")[:120],
        "availability": _sample_availability(sample),
    } for index, sample in enumerate(samples)]
    keys = list(_sample_availability({}))
    benchmark_availability = {key: bool(samples) and all(_sample_availability(sample)[key] for sample in samples) for key in keys}
    return {"module": module, "samples": items, "latest_id": items[-1]["id"] if items else None, "benchmark_availability": benchmark_availability}


@app.post('/api/eval/sync/{module}')
def sync_workspace(module: str):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    if _running_jobs.get(module, {}).get('status') == 'running':
        raise HTTPException(409, 'Wait for the active evaluation before syncing.')
    from workspace_samples import workspace_samples, merge_samples, recover_research_rankings
    from deterministic_eval import write_json
    incoming = workspace_samples(module, EVAL_DIR.parent)
    path = DATASET_DIR/f'{module}.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'module': module, 'metadata': {'reference_type': 'missing'}, 'samples': []}
    merged, changed = merge_samples(data.get('samples', []), incoming)
    if module == 'research':
        changed += recover_research_rankings({'samples': merged}, EVAL_DIR.parent)
    if changed:
        if path.exists():
            write_json(DATASET_DIR/'history'/f'{module}_{digest(data)}.json', data)
        data['samples'] = merged
        data.setdefault('metadata', {})['n_samples'] = len(merged)
        write_json(path, data)
    references = {'attached': 0, 'conflicts': 0}
    if module == 'legal_qa':
        from evaluation.project_references import attach_existing_references
        references = attach_existing_references(EVAL_DIR.parent)
    return {'status': 'synced', 'workspace_records': len(incoming), 'changed_samples': changed, 'n_samples': len(merged), 'existing_references_attached': references['attached'], 'message': 'No model calls were made. Add references or relevance judgments where required.'}


@app.get('/api/eval/operational/{module}')
def operational_evaluation(module: str, threshold: float = 0.5):
    """Calculate automatic K=5 pipeline measurements from captured workspace records."""
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    if not 0 <= threshold <= 1:
        raise HTTPException(422, 'Threshold must be between 0 and 1')
    result = automatic_retrieval.report(module, threshold)
    result.update({'module': module, 'calculated_at': datetime.now(timezone.utc).isoformat()})
    return result


from automatic_retrieval import AutomaticRetrieval
automatic_retrieval = AutomaticRetrieval(DATASET_DIR, RESULT_DIR / 'cosine_cache.sqlite', MODULES, sync_workspace)


@app.on_event('startup')
def start_automatic_retrieval():
    automatic_retrieval.start()


@app.on_event('shutdown')
def stop_automatic_retrieval():
    automatic_retrieval.stop()


class AnnotationRequest(BaseModel):
    revision: str
    reference: Optional[str] = None
    retrieved_ids: Optional[list[str]] = None
    relevance_labels: Optional[dict[str, float]] = None
    judgments_complete: bool = False
    reference_passage_ids: list[str] = Field(default_factory=list)
    reviewer: Optional[str] = None
    reference_reviewed: bool = False
    candidate_pool_version: Optional[str] = None


class BenchmarkImportRequest(BaseModel):
    samples: list[dict] = Field(min_length=1, max_length=1000)


@app.post('/api/eval/import/{module}')
def import_benchmark(module: str, request: BenchmarkImportRequest):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    if _running_jobs.get(module, {}).get('status') == 'running':
        raise HTTPException(409, 'Wait for the active run before importing.')
    ids = set()
    clean = []
    for sample in request.samples:
        sample_id = sample.get('id')
        if not isinstance(sample_id, str) or not sample_id or sample_id in ids:
            raise HTTPException(422, 'Every sample needs a unique, non-empty string id.')
        ids.add(sample_id)
        if not isinstance(sample.get('response', ''), str) or not isinstance(sample.get('user_input', ''), str):
            raise HTTPException(422, f'{sample_id}: response and question must be strings.')
        if sample.get('reference') is not None and not isinstance(sample['reference'], str):
            raise HTTPException(422, f'{sample_id}: reference must be a string.')
        if sample.get('relevance_labels') is not None:
            try:
                validate_retrieval(sample, ['precision_at_5'])
            except ValueError as error:
                raise HTTPException(422, f'{sample_id}: {error}')
        allowed = ('id', 'user_input', 'response', 'reference', 'retrieved_ids', 'relevance_labels', 'judgments_complete', 'field', 'retrieved_contexts')
        clean.append({**{key: sample[key] for key in allowed if key in sample}, 'metadata': {'reference_type': 'user_supplied'}, 'scores': {}})
    path = DATASET_DIR / f'{module}.json'
    from deterministic_eval import write_json
    if path.exists():
        original = json.loads(path.read_text(encoding='utf-8'))
        write_json(DATASET_DIR/'history'/f'{module}_{digest(original)}.json', original)
    write_json(path, {'module': module, 'metadata': {'reference_type': 'user_supplied', 'n_samples': len(clean)}, 'samples': clean})
    return {'status': 'imported', 'n_samples': len(clean)}


@app.get('/api/eval/annotation/{module}/{sample_id}')
def read_annotation(module: str, sample_id: str):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    path = DATASET_DIR / f'{module}.json'
    if not path.exists():
        raise HTTPException(404, 'No dataset. Prepare samples before annotation.')
    data = json.loads(path.read_text(encoding='utf-8'))
    sample = next((s for s in data['samples'] if str(s.get('id')) == sample_id), None)
    if sample is None:
        raise HTTPException(404, 'Sample not found')
    return {'revision': digest(data), 'sample': {key: sample.get(key) for key in ('id', 'user_input', 'response', 'reference', 'retrieved_ids', 'retrieved_contexts', 'relevance_labels', 'judgments_complete')}, 'reference_type': sample.get('metadata', {}).get('reference_type', data.get('metadata', {}).get('reference_type', 'unknown'))}


@app.post('/api/eval/evidence/index')
def index_pdf_evidence():
    from pdf_evidence import index_pdfs
    return index_pdfs()


@app.get('/api/eval/evidence/documents')
def evidence_documents():
    from pdf_evidence import documents
    return {'documents': documents()}


@app.get('/api/eval/evidence/pdf/{document_id}')
def evidence_pdf(document_id: str):
    from pdf_evidence import original_pdf
    try:
        path = original_pdf(document_id)
    except ValueError as error:
        raise HTTPException(404, str(error))
    return FileResponse(path, media_type='application/pdf', filename=path.name, content_disposition_type='inline')


@app.get('/api/eval/evidence/coverage/{module}')
def evidence_coverage(module: str):
    if module not in MODULES:
        raise HTTPException(404, 'Unknown module')
    from pdf_evidence import documents, evidence_matches
    path = DATASET_DIR/f'{module}.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'samples': []}
    rows = []
    for sample in data.get('samples', []):
        matched = evidence_matches(sample)
        rows.append({'id': sample['id'], 'reference_present': bool(sample.get('reference')), 'reference_type': sample.get('metadata', {}).get('reference_type', data.get('metadata', {}).get('reference_type','missing')), 'source_matches': matched, 'retrieved_ids_present': bool(sample.get('retrieved_ids')), 'relevance_labels_present': bool(sample.get('relevance_labels'))})
    return {'documents': len(documents()), 'samples': len(rows), 'source_linked': sum(bool(row['source_matches']) for row in rows),
            'missing_references': sum(not row['reference_present'] for row in rows), 'samples_with_relevance_labels': sum(row['relevance_labels_present'] for row in rows), 'items': rows}


@app.get('/api/eval/evidence/candidates/legal_qa')
def actual_qa_candidates(query: str = '', offset: int = 0):
    from pdf_evidence import qa_candidates
    items = qa_candidates()
    version = digest(sorted(item['id'] for item in items))
    filtered = [item for item in items if not query or query.casefold() in (item['case_name']+' '+item['text']).casefold()]
    return {'items': filtered[max(0,offset):max(0,offset)+20], 'total': len(filtered), 'pool_size': len(items), 'pool_version': version}


@app.get('/api/eval/evidence/candidates/research')
def actual_research_candidates(query: str = '', offset: int = 0):
    from workspace_samples import research_candidates
    items = research_candidates(EVAL_DIR.parent)
    filtered = [item for item in items if not query or query.casefold() in (item['case_name']+' '+item['text']).casefold()]
    return {'items': filtered[max(0,offset):max(0,offset)+20], 'total': len(filtered), 'pool_size': len(items), 'pool_version': digest(sorted(item['id'] for item in items))}


@app.get('/api/eval/evidence/passages/{document_id}')
def evidence_passages(document_id: str, query: str = '', offset: int = 0):
    from pdf_evidence import passages
    return passages(document_id, query[:300], offset=max(0, offset))


@app.get('/api/eval/evidence/matches/{module}/{sample_id}')
def matched_evidence(module: str, sample_id: str):
    from pdf_evidence import evidence_matches
    record = read_annotation(module, sample_id)
    return {'matches': evidence_matches(record['sample'])}


@app.put('/api/eval/annotation/{module}/{sample_id}')
def save_annotation(module: str, sample_id: str, request: AnnotationRequest):
    current = read_annotation(module, sample_id)
    if current['revision'] != request.revision:
        raise HTTPException(409, 'Dataset changed. Reload the sample before saving.')
    if _running_jobs.get(module, {}).get('status') == 'running':
        raise HTTPException(409, 'Wait for the active run to finish before editing annotations.')
    path = DATASET_DIR / f'{module}.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    sample = next(s for s in data['samples'] if str(s.get('id')) == sample_id)
    if request.reference_reviewed and not (request.reviewer or '').strip():
        raise HTTPException(422, 'Provide the reviewer name to record human review.')
    evidence = []
    if request.reference_passage_ids:
        from pdf_evidence import selected_passages
        try:
            evidence = selected_passages(request.reference_passage_ids)
        except ValueError as error:
            raise HTTPException(422, str(error))
        if request.reference != '\n\n'.join(item['text'] for item in evidence):
            raise HTTPException(422, 'Source-excerpt reference must exactly match the selected passages. Clear the source selection to save an edited reference.')
    if request.reference is not None:
        if not request.reference.strip():
            raise HTTPException(422, 'Reference answer cannot be empty.')
        sample['reference'] = request.reference
        meta = sample.setdefault('metadata', {})
        meta['reference_type'] = 'human_reviewed' if request.reference_reviewed else 'source_excerpt_selected' if evidence else 'user_supplied'
        meta['reference_evidence'] = [{key: item[key] for key in ('id','document_id','filename','page','sha256')} for item in evidence]
        meta['reference_review'] = {'reviewer': request.reviewer, 'reviewed': request.reference_reviewed, 'recorded_at': datetime.now(timezone.utc).isoformat()}
        if 'provenance' in meta:
            meta['provenance'].update(reference_sha256=digest(request.reference), reference_type=meta['reference_type'], human_approved=request.reference_reviewed)
        data.setdefault('metadata', {})['reference_type'] = 'mixed_or_user_supplied'
    if request.retrieved_ids is not None or request.relevance_labels is not None:
        candidate = {**sample, 'retrieved_ids': request.retrieved_ids, 'relevance_labels': request.relevance_labels, 'judgments_complete': request.judgments_complete}
        try:
            validate_retrieval(candidate, ['precision_at_5'])
        except ValueError as error:
            raise HTTPException(422, str(error))
        if request.candidate_pool_version and request.judgments_complete:
            from pdf_evidence import qa_candidates
            from workspace_samples import research_candidates
            pool_ids = {item['id'] for item in (research_candidates(EVAL_DIR.parent) if module == 'research' else qa_candidates())}
            if digest(sorted(pool_ids)) != request.candidate_pool_version:
                raise HTTPException(409, 'The retrieval index changed. Reload candidates before confirming pool completeness.')
            if module == 'research' and not set(request.retrieved_ids or []) <= pool_ids:
                raise HTTPException(422, 'This historical ranking contains results outside the current local index. Grade returned results for Precision/MRR/Hit Rate. Recall/MAP/nDCG need an imported complete candidate pool covering those historical/external results.')
            if not pool_ids <= set(request.relevance_labels or {}):
                raise HTTPException(422, f'{len(pool_ids - set(request.relevance_labels or {}))} current-index chunks remain unjudged. Leave pool completeness unchecked to calculate Precision/MRR/Hit Rate only.')
        sample.update({key: candidate[key] for key in ('retrieved_ids', 'relevance_labels', 'judgments_complete')})
        sample.setdefault('metadata', {})['judgment_provenance'] = {'origin': 'user_annotated', 'candidate_pool_version': request.candidate_pool_version, 'recorded_at': datetime.now(timezone.utc).isoformat()}
    archive = DATASET_DIR/'history'/f'{module}_{digest(data)}_before_edit.json'
    archive.parent.mkdir(exist_ok=True)
    if not archive.exists():
        archive.write_bytes(path.read_bytes())
    from deterministic_eval import write_json
    write_json(path, data)
    return {'status': 'saved', 'revision': digest(data)}


# ─────────────────────────────────────────────
# Job runner (background tasks)
# ─────────────────────────────────────────────

def _run_job(module: str, step: str, request: Optional[EvaluationRunRequest] = None, fingerprint: str = ""):
    """Launch build_datasets or run_eval as subprocess. Updates _running_jobs."""
    script_map = {
        "build": EVAL_DIR / "build_datasets.py",
        "eval": EVAL_DIR / "run_eval.py",
    }
    script = script_map.get(step)
    if step == 'eval' and request and request.metrics and set(request.metrics) <= set(LOCAL_METRICS):
        script = EVAL_DIR / 'deterministic_eval.py'
    if not script or not script.exists():
        _running_jobs[module] = {"status": "error", "message": f"Script not found: {script}"}
        return

    job_key = f"{step}_{module}"
    _running_jobs[module] = {
        "status": "running",
        "step": step,
        "started_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "job_key": job_key,
    }
    if step == "build":
        _save_progress(module, {"status": "running", "phase": "building_dataset", "metrics": request.metrics if request else [], "completed": [], "failed": [], "current_metric": None, "total": len(request.metrics) if request else 0})

    try:
        command = [_PYTHON, str(script), "--module", module]
        if step == "eval" and request:
            if request.metrics:
                command.extend(["--metrics", ",".join(request.metrics)])
            command.extend(["--target", request.target, "--request-fingerprint", fingerprint])
            if request.sample_ids:
                command.extend(["--sample-ids", ",".join(request.sample_ids)])
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=1800,  # 30 min max
        )
        if result.returncode == 0:
            _running_jobs[module] = {
                "status": "done",
                "step": step,
                "finished_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "stdout_tail": result.stdout[-2000:],
            }
            if step == 'build':
                _save_progress(module, {'status': 'done', 'phase': 'dataset_ready', 'current_metric': None, 'completed': [], 'failed': []})
        else:
            _running_jobs[module] = {
                "status": "error",
                "step": step,
                "returncode": result.returncode,
                "stderr_tail": result.stderr[-2000:],
                "stdout_tail": result.stdout[-1000:],
            }
            _save_progress(module, {'status': 'error', 'phase': 'failed', 'error': result.stderr[-2000:] or result.stdout[-1000:]})
    except subprocess.TimeoutExpired:
        _running_jobs[module] = {"status": "timeout", "step": step}
    except Exception as e:
        _running_jobs[module] = {"status": "error", "step": step, "message": str(e)}


@app.post("/api/eval/run/{module}")
def run_evaluation(
    module: str,
    background_tasks: BackgroundTasks,
    request: Optional[EvaluationRunRequest] = None,
):
    """
    POST /api/eval/run/<module>
    Triggers: build_datasets (if needed) then run_eval for the module.
    """
    if module not in MODULES and module != "all":
        raise HTTPException(status_code=400, detail=f"Unknown module: {module}")

    request = request or EvaluationRunRequest()
    if request.target not in {"current", "saved", "benchmark"}:
        raise HTTPException(status_code=400, detail="Target must be current, saved, or benchmark.")
    requested_metrics = request.metrics
    allowed_metrics = {item['id'] for item in metric_catalog().get(module, []) if item.get('supported')}
    if not requested_metrics and module != 'all':
        requested_metrics = [item['id'] for item in local_catalog(module) if item['recommended']]
        request.metrics = requested_metrics
    unknown_metrics = sorted(set(requested_metrics) - allowed_metrics)
    if unknown_metrics:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported metrics for '{module}': {', '.join(unknown_metrics)}",
        )
    if set(requested_metrics) & set(LOCAL_METRICS) and not set(requested_metrics) <= set(LOCAL_METRICS):
        raise HTTPException(422, 'Run primary deterministic metrics and optional AI diagnostics separately.')
    if request.target in {"current", "saved"} and not request.sample_ids:
        raise HTTPException(status_code=400, detail=f"A sample must be selected for the '{request.target}' target.")

    dataset_path = DATASET_DIR / f'{module}.json'
    dataset_data = json.loads(dataset_path.read_text(encoding='utf-8')) if dataset_path.exists() else None
    if set(requested_metrics) <= set(LOCAL_METRICS) and module != 'all':
        if not dataset_data:
            raise HTTPException(422, 'No prepared dataset. Add evaluation samples and references before scoring; no model will be called automatically.')
        chosen = [s for s in dataset_data.get('samples', []) if not request.sample_ids or str(s.get('id')) in request.sample_ids]
        if not chosen:
            raise HTTPException(422, 'No matching samples selected.')
        for sample in chosen:
            if set(requested_metrics) & set(RETRIEVAL):
                try:
                    validate_retrieval(sample, [m for m in requested_metrics if m in RETRIEVAL])
                except ValueError as error:
                    raise HTTPException(422, f"Sample {sample.get('id')}: {error}")
            if set(requested_metrics) & set(GENERATION) and (not isinstance(sample.get('reference'), str) or not sample['reference'].strip()):
                raise HTTPException(422, f"Sample {sample.get('id')} needs a reference answer.")
            if set(requested_metrics) & set(GENERATION) and not isinstance(sample.get('response'), str):
                raise HTTPException(422, f"Sample {sample.get('id')} needs a generated response.")
            for metric in set(requested_metrics) - set(RETRIEVAL + GENERATION):
                try:
                    measured(sample, metric)
                except ValueError as error:
                    raise HTTPException(422, f"Sample {sample.get('id')}: {error}")
    if module == 'comprehension' and dataset_data and not set(requested_metrics) <= set(LOCAL_METRICS):
        selected_data = {**dataset_data, 'samples': [sample for sample in dataset_data.get('samples', []) if not request.sample_ids or str(sample.get('id')) in request.sample_ids]}
        audit = audit_dataset(selected_data)
        if not audit['valid']:
            raise HTTPException(422, f"Benchmark alignment check failed for {len(audit['rejected'])} samples. Rebuild the dataset with the original judgment files. No evaluation was started.")
    fingerprint_payload = {"module": module, "metrics": sorted(requested_metrics), "target": request.target, "sample_ids": sorted(request.sample_ids), 'dataset_version': digest(dataset_data), 'judge_model': None if set(requested_metrics) <= set(LOCAL_METRICS) else JUDGE_MODEL, 'evaluator_version': 'quality-v4'}
    fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")).hexdigest()
    existing = _read_result(module) if module != "all" else None
    existing_scores = existing.get('aggregate', {}) if existing else {}
    requested_scores_valid = bool(existing_scores) and all(existing_scores.get(name) is not None for name in (requested_metrics or existing_scores.keys()))
    if not request.force and existing and requested_scores_valid and existing.get("metadata", {}).get("request_fingerprint") == fingerprint:
        return {"status": "existing", "module": module, "fingerprint": fingerprint, "message": "An identical evaluation already exists."}

    # Prevent duplicate runs
    mods_to_run = LEGACY_MODULES if module == "all" else [module]
    for mod in mods_to_run:
        job = _running_jobs.get(mod)
        if job and job.get("status") == "running":
            return JSONResponse(
                status_code=409,
                content={"detail": f"Evaluation for '{mod}' is already running."},
            )

    def _pipeline(mod: str):
        has_dataset = (DATASET_DIR / f"{mod}.json").exists()
        if not has_dataset:
            _run_job(mod, "build", request, fingerprint)
            # check if build succeeded
            if not (DATASET_DIR / f"{mod}.json").exists():
                return
        _run_job(mod, "eval", request, fingerprint)

    for mod in mods_to_run:
        _running_jobs[mod] = {'status': 'running', 'step': 'queued'}
        _save_progress(mod, {"status": "running", "phase": "queued", "metrics": requested_metrics, "completed": [], "failed": [], "current_metric": None, "total": len(requested_metrics)})
        background_tasks.add_task(_pipeline, mod)

    return {
        "status": "started",
        "modules": mods_to_run,
        "metrics": requested_metrics or "all",
        "fingerprint": fingerprint,
        "message": f"Evaluation pipeline started for {mods_to_run}. Check /api/eval/status.",
    }


@app.post("/api/eval/build/{module}")
def build_dataset(module: str, background_tasks: BackgroundTasks):
    """POST /api/eval/build/<module> — only runs dataset building step."""
    if module not in MODULES and module != "all":
        raise HTTPException(status_code=400, detail=f"Unknown module: {module}")
    if module in ('agentic', 'document_retrieval'):
        raise HTTPException(422, 'Use Sync saved workspace outputs for this module; model-generated benchmark building is not supported.')
    mods_to_run = LEGACY_MODULES if module == "all" else [module]
    for mod in mods_to_run:
        if _running_jobs.get(mod, {}).get('status') == 'running':
            raise HTTPException(409, 'An evaluation or rebuild is already running for this module.')
    for mod in mods_to_run:
        _running_jobs[mod] = {'status': 'running', 'step': 'build'}
        _save_progress(mod, {'status': 'running', 'phase': 'building_dataset', 'current_metric': None, 'completed': [], 'failed': []})
        background_tasks.add_task(_run_job, mod, "build")
    return {"status": "started", "modules": mods_to_run}


# ─────────────────────────────────────────────
# Metrics glossary (for the UI tooltip)
# ─────────────────────────────────────────────

METRIC_GLOSSARY = {
    "faithfulness": "Measures whether the answer is factually consistent with the retrieved contexts. Score 0–1 (higher=better).",
    "response_relevancy": "Measures how relevant the answer is to the question. Score 0–1.",
    "llm_context_precision_with_reference": "Measures whether relevant information in the context is ranked highly. Score 0–1.",
    "context_recall": "Measures how much of the reference answer is covered by the retrieved contexts. Score 0–1.",
    "factual_correctness": "Measures the factual accuracy of the response against the reference answer. Score 0–1.",
    "semantic_similarity": "Cosine similarity between the response embedding and reference embedding. Score 0–1.",
    "context_entity_recall": "Measures whether named entities in the reference appear in the context. Score 0–1.",
    "cites_page_numbers": "Custom: whether the response cites specific page numbers from the source. 1=yes, 0=no.",
    "covers_core_elements": "Custom: whether the summary covers facts, legal issue, and final decision. 1=yes, 0=no.",
    "no_invented_details": "Custom: whether the summary avoids invented parties or sections. 1=yes, 0=no.",
    "field_is_complete": "Custom: whether the extracted field fully captures the judgment content. 1=yes, 0=no.",
}

METRIC_CATALOG = {
    "comprehension": [
        {"id": "extraction_precision", "label": "Extraction precision", "recommended": True, "requires": "Reference extraction; lexical overlap for prose"},
        {"id": "extraction_recall", "label": "Extraction recall", "recommended": True, "requires": "Reference extraction; lexical overlap for prose"},
        {"id": "extraction_f1", "label": "Extraction F1", "recommended": True, "requires": "Reference extraction; lexical overlap for prose"},
        {"id": "exact_match", "label": "Exact match", "recommended": True, "requires": "Reference extraction; normalized text comparison"},
        {"id": "faithfulness", "label": "Grounding", "recommended": True, "requires": "Source judgment"},
        {"id": "factual_correctness", "label": "Factual correctness", "recommended": True, "requires": "Reference extraction"},
        {"id": "semantic_similarity", "label": "Semantic similarity", "recommended": False, "requires": "Reference extraction"},
        {"id": "field_is_complete", "label": "Field completeness", "recommended": True, "requires": "Source judgment"},
    ],
    "legal_qa": [
        {"id": "faithfulness", "label": "Faithfulness", "recommended": True, "requires": "Retrieved context"},
        {"id": "response_relevancy", "label": "Answer relevancy", "recommended": True, "requires": "Question"},
        {"id": "llm_context_precision_with_reference", "label": "Context precision", "recommended": False, "requires": "Reference answer"},
        {"id": "context_recall", "label": "Context recall", "recommended": False, "requires": "Reference answer"},
        {"id": "factual_correctness", "label": "Answer correctness", "recommended": True, "requires": "Reference answer"},
        {"id": "cites_page_numbers", "label": "Citation accuracy", "recommended": True, "requires": "Page-labelled context"},
    ],
    "summary": [
        {"id": "faithfulness", "label": "Faithfulness", "recommended": True, "requires": "Source judgment"},
        {"id": "response_relevancy", "label": "Summary relevancy", "recommended": False, "requires": "Summary request"},
        {"id": "covers_core_elements", "label": "Core-element coverage", "recommended": True, "requires": "Source judgment"},
        {"id": "no_invented_details", "label": "No invented details", "recommended": True, "requires": "Source judgment"},
    ],
    "research": [
        {"id": "llm_context_precision_with_reference", "label": "Retrieval precision", "recommended": True, "requires": "Reference answer"},
        {"id": "context_recall", "label": "Retrieval recall", "recommended": True, "requires": "Reference answer"},
        {"id": "context_entity_recall", "label": "Entity recall", "recommended": False, "requires": "Reference entities"},
    ],
}

FULL_METRIC_CATALOG = [
    {"id": "faithfulness", "label": "Faithfulness / grounding", "category": "Answer quality", "requirements": ["response", "contexts"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "response_relevancy", "label": "Answer relevancy", "category": "Answer quality", "requirements": ["question", "response"], "modules": ["legal_qa", "summary"]},
    {"id": "factual_correctness", "label": "Factual correctness", "category": "Answer quality", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "semantic_similarity", "label": "Semantic similarity", "category": "Text comparison", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "bleu", "label": "BLEU", "category": "Text comparison", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "rouge_l", "label": "ROUGE-L", "category": "Text comparison", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "bertscore", "label": "BERTScore", "category": "Text comparison", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "llm_context_precision_with_reference", "label": "Context precision", "category": "RAG context", "requirements": ["contexts", "reference"], "modules": ["legal_qa", "research"]},
    {"id": "context_recall", "label": "Context recall", "category": "RAG context", "requirements": ["contexts", "reference"], "modules": ["legal_qa", "research"]},
    {"id": "context_entity_recall", "label": "Context entity recall", "category": "RAG context", "requirements": ["contexts", "reference"], "modules": ["legal_qa", "research"]},
    {"id": "precision_at_5", "label": "Precision@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "recall_at_5", "label": "Recall@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "f1_at_5", "label": "F1@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "hit_rate_at_5", "label": "Hit Rate@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "mrr_at_5", "label": "MRR@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "map_at_5", "label": "MAP@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "dcg_at_5", "label": "DCG@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "ndcg_at_5", "label": "nDCG@5", "category": "Ranked retrieval", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "ann_recall_at_5", "label": "ANN Recall@5", "category": "Vector search", "requirements": ["relevance_labels"], "modules": ["legal_qa", "research"]},
    {"id": "context_relevance", "label": "Context relevance", "category": "RAG context", "requirements": ["question", "contexts"], "modules": ["legal_qa", "research"]},
    {"id": "cites_page_numbers", "label": "Citation accuracy", "category": "Legal validation", "requirements": ["response", "contexts"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "citation_precision", "label": "Citation precision", "category": "Legal validation", "requirements": ["response", "contexts"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "citation_recall", "label": "Citation recall", "category": "Legal validation", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
    {"id": "extraction_precision", "label": "Extraction precision", "category": "Extraction", "requirements": ["response", "reference"], "modules": ["comprehension"]},
    {"id": "extraction_recall", "label": "Extraction recall", "category": "Extraction", "requirements": ["response", "reference"], "modules": ["comprehension"]},
    {"id": "extraction_f1", "label": "Extraction F1", "category": "Extraction", "requirements": ["response", "reference"], "modules": ["comprehension"]},
    {"id": "exact_match", "label": "Exact match", "category": "Extraction", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa"]},
    {"id": "field_is_complete", "label": "Field completeness", "category": "Extraction", "requirements": ["response", "contexts"], "modules": ["comprehension"]},
    {"id": "covers_core_elements", "label": "Core-element coverage", "category": "Summarization", "requirements": ["response", "contexts"], "modules": ["summary"]},
    {"id": "no_invented_details", "label": "No invented details", "category": "Summarization", "requirements": ["response", "contexts"], "modules": ["summary"]},
    {"id": "retrieval_latency", "label": "Retrieval latency", "category": "Performance", "requirements": ["latency"], "modules": ["legal_qa", "research"]},
    {"id": "end_to_end_latency", "label": "End-to-end latency", "category": "Performance", "requirements": ["latency"], "modules": ["comprehension", "legal_qa", "summary", "research"]},
    {"id": "throughput", "label": "Retrieval throughput", "category": "Performance", "requirements": ["latency"], "modules": ["legal_qa", "research"]},
    {"id": "index_build_time", "label": "Index build time", "category": "Performance", "requirements": ["latency"], "modules": ["research"]},
    {"id": "index_memory", "label": "Index memory consumption", "category": "Performance", "requirements": ["latency"], "modules": ["research"]},
    {"id": "compression_ratio", "label": "Compression ratio", "category": "Summarization", "requirements": ["response", "contexts"], "modules": ["summary"]},
    {"id": "human_legal_accuracy", "label": "Human legal accuracy", "category": "Human review", "requirements": ["response", "reference"], "modules": ["comprehension", "legal_qa", "summary"]},
]


@app.get("/api/eval/glossary")
def glossary():
    return METRIC_GLOSSARY


@app.get("/api/eval/catalog")
def metric_catalog():
    """Return only the agreed metrics for each module."""
    module_metrics = {
        "comprehension": {"extraction_precision", "extraction_recall", "extraction_f1", "exact_match", "factual_correctness", "faithfulness", "field_is_complete"},
        "legal_qa": {"factual_correctness", "response_relevancy", "faithfulness", "bertscore", "cites_page_numbers", "precision_at_5", "recall_at_5", "ndcg_at_5", "mrr_at_5"},
        "summary": {"rouge_l", "bertscore", "faithfulness", "covers_core_elements", "factual_correctness"},
        "research": {"precision_at_5", "recall_at_5", "ndcg_at_5", "mrr_at_5", "hit_rate_at_5"},
    }
    output = {}
    for module in MODULES:
        supported = {item["id"]: item for item in METRIC_CATALOG.get(module, [])}
        output[module] = [{
            **metric,
            "recommended": supported.get(metric["id"], {}).get("recommended", False),
            "requires": supported.get(metric["id"], {}).get("requires", ", ".join(metric["requirements"])),
            "supported": metric["id"] in supported,
            "applicable": module in metric["modules"],
        } for metric in FULL_METRIC_CATALOG if metric["id"] in module_metrics.get(module, set())]
    output["document_retrieval"] = [
        {"id": metric_id, "label": label, "category": "Document acquisition", "requirements": [], "requires": requirement, "recommended": True, "supported": False, "applicable": True}
        for metric_id, label, requirement in [
            ("retrieval_success_rate", "Download / retrieval success rate", "Acquisition attempt and success records"),
            ("document_coverage", "Document coverage", "Expected document list and acquired IDs"),
            ("duplicate_rate", "Duplicate rate", "Acquired document hashes"),
            ("parsing_success", "Parsing success rate", "Document parsing outcomes"),
            ("metadata_completeness", "Metadata completeness", "Required document metadata fields"),
        ]
    ]
    for module in MODULES:
        diagnostics = [dict(item, category='Optional AI diagnostics', recommended=False, deterministic=False) for item in output[module] if item['supported'] and item['id'] not in set(RETRIEVAL + GENERATION) and item['id'] not in ('extraction_precision', 'extraction_recall', 'extraction_f1')]
        output[module] = local_catalog(module) + diagnostics
    return output


# ─────────────────────────────────────────────
# Live evaluation (real user interactions)
# ─────────────────────────────────────────────

def _get_reader():
    # Ragas/PDF imports and data-store scans are needed only for live-store
    # operations, not catalogue, benchmark, status or result requests.
    from store_reader import reader
    return reader

@app.get("/api/eval/stats")
def system_stats():
    """Return comprehensive cross-module dataset counts, link rates, and live activity."""
    return _get_reader().get_stats()


@app.get("/api/eval/live/events")
def live_event_counts():
    """
    Returns the number of real user interactions logged per module.
    Used by the dashboard to show 'N real interactions logged'.
    """
    counts = event_counts()
    stats = _get_reader().get_stats()
    preview = {}
    for mod in MODULES:
        events = read_events(mod, last_n=3)
        preview[mod] = [
            {"user_input": e.get("user_input", "")[:80],
             "ts": e.get("ts", "")}
            for e in events
        ]
    return {
        "counts": counts,
        "store_counts": stats["counts"],
        "recent_preview": preview,
    }


_live_running: dict[str, bool] = {}

def _run_live_eval(module: str):
    """Background worker: runs live_eval for one module."""
    global _live_running
    _live_running[module] = True
    try:
        result = subprocess.run(
            [_PYTHON, str(EVAL_DIR / "live_eval.py"),
             "--module", module,
             "--max-samples", str(SAMPLE_LIMIT)],
            capture_output=True,
            text=True,
            timeout=600,
            cwd=str(EVAL_DIR.parent),
        )
        _running_jobs[f"live_{module}"] = {
            "status": "done" if result.returncode == 0 else "error",
            "returncode": result.returncode,
            "stdout_tail": result.stdout[-1000:],
            "stderr_tail": result.stderr[-500:],
            "finished_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
    except subprocess.TimeoutExpired:
        _running_jobs[f"live_{module}"] = {"status": "timeout"}
    except Exception as e:
        _running_jobs[f"live_{module}"] = {"status": "error", "message": str(e)}
    finally:
        _live_running[module] = False


@app.post("/api/eval/live/run/{module}")
def run_live_evaluation(module: str, background_tasks: BackgroundTasks):
    """
    POST /api/eval/live/run/<module>
    Scores real data (store records + user interaction events) with reference-free Ragas metrics.
    Runs on genuine system records with zero artificial gating.
    """
    if module not in MODULES and module != "all":
        raise HTTPException(status_code=400, detail=f"Unknown module: {module}")

    mods = MODULES if module == "all" else [module]
    stats = _get_reader().get_stats()
    runnable = [m for m in mods if stats["counts"].get(m, 0) > 0 or event_counts().get(m, 0) > 0]

    for mod in runnable:
        if not _live_running.get(mod):
            background_tasks.add_task(_run_live_eval, mod)

    return {
        "status": "started" if runnable else "insufficient_data",
        "running": runnable,
        "store_counts": stats["counts"],
        "event_counts": event_counts(),
        "message": (
            f"Real data scoring started for {runnable}. Genuine Ragas metrics will appear in ~1-2 min."
            if runnable else
            "No data found in module stores or event logs."
        ),
    }


@app.get("/api/eval/live/status")
def live_status():
    """Returns store counts, cross-module links, event counts + scoring progress."""
    counts = event_counts()
    stats = _get_reader().get_stats()
    return {
        "event_counts": counts,
        "store_counts": stats["counts"],
        "total_records": stats["total_records"],
        "scoring_in_progress": {m: _live_running.get(m, False) for m in MODULES},
        "ready_modules": [m for m in MODULES if stats["counts"].get(m, 0) > 0 or counts.get(m, 0) > 0],
    }
