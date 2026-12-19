"""Read recorded Agentic candidate text; never turn source metadata into evidence."""
import json
from pathlib import Path


def sample(task_id, task, root):
    from agentic_ai.evaluation_capture import read_document
    steps = task.get('execution_steps') or []
    stages = [step.get('output_data', {}).get('evaluation') for step in steps if isinstance(step, dict)]
    stages = [stage for stage in stages if isinstance(stage, dict) and stage.get('version') == 1]
    chosen = next((stage for stage in reversed(stages) if any(row.get('selected') for row in stage.get('candidate_documents', []))), None)
    chosen = chosen or next((stage for stage in reversed(stages) if stage.get('candidate_documents')), None)
    chosen = chosen or next((stage for stage in reversed(stages) if stage.get('retrieval_recorded')), {})
    items, missing = [], False
    for row in chosen.get('candidate_documents', []):
        try:
            text = read_document(row['id'], Path(root).resolve())
        except Exception:
            text = None
        if not text:
            missing = True
            continue
        items.append({**row, 'text':text})
    request = task.get('request') or (task.get('user_intent') if task.get('user_intent') != 'AI-generated legal answer' else '') or ''
    result = {'id':str(task_id), 'user_input':request, 'response':task.get('final_response', ''),
        'captured_at':task.get('timestamp', ''), 'execution_steps':steps,
        'workflow_status':task.get('workflow_status', 'unknown'),
        'retrieved_contexts':[row['text'] for row in items] if not missing else [],
        'retrieved_ids':[row['id'] for row in items], 'retrieved_items':items,
        'used_chunk_ids':[row['id'] for row in items if row.get('selected')],
        'retrieval_recorded':bool(chosen.get('retrieval_recorded')) and not missing,
        'retrieval_unit':'candidate_document', 'source_origin':chosen.get('route', ''),
        'metadata':{'reference_type':'missing', 'evidence_provenance':'recorded candidate documents' if items and not missing else 'missing actual retrieval evidence'}}
    result['answer_checks'] = (task.get('diagnostics') or {}).get('answer_checks') or next((step.get('output_data', {}).get('answer_checks') for step in reversed(steps) if step.get('output_data', {}).get('answer_checks')), [])
    if items and not missing:
        selected_step = next((step for step in steps if step.get('output_data', {}).get('evaluation') is chosen), {})
        result['recall_pool_request'] = chosen.get('pool_request') or {'route':chosen.get('route'),
            'query':selected_step.get('output_data', {}).get('query') or request,
            'seeds':chosen.get('candidate_documents', []), 'historical':True}
    duration = chosen.get('retrieval_latency_ms')
    if isinstance(duration, (float,int)) and duration >= 0:
        result['retrieval_latency_ms'] = duration
    total = task.get('latency_seconds')
    if isinstance(total, (float,int)) and total > 0:
        result['workflow_latency_ms'] = total*1000
    selected = next((step.get('output_data', {}).get('source') for step in reversed(steps) if step.get('output_data', {}).get('source')), {})
    result.update(source_name=selected.get('filename', ''), source_url=selected.get('url', ''),
        benchmark_eligible=task.get('workflow_status') == 'approved' and bool(selected),
        eligibility_reason='Approved with a supporting source' if task.get('workflow_status') == 'approved' and selected else 'Workflow not approved or supporting source missing')
    return result


def read_samples(root):
    path = Path(root)/'agentic_ai/runtime/task_history.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    return [sample(key, task, root) for key, task in data.items()]
