"""Read actual workspace outputs without PDF extraction, AI calls or Ragas."""
import json
import hashlib
from pathlib import Path
try:
    from .capture import bind_ids
except ImportError:
    from capture import bind_ids


def load(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def research_candidates(root):
    """Use the same document identity and returned snippet as semantic_search."""
    data = load(Path(root)/'rbackend'/'vector_metadata.json', {})
    items = []
    for file_hash, meta in data.items():
        text = meta.get('text') or ''
        if not text: continue
        result = bind_ids([{'file_hash': file_hash, 'text': text[:300]+'...'}])[0]
        items.append({'id': result['chunk_id'], 'case_name': meta.get('filename', file_hash),
                      'text': text, 'page_refs': [], 'saved_context': (text[:300]+'...\n'+(meta.get('analysis') or {}).get('summary', '')).strip()})
    return items


def recover_research_rankings(data, root):
    """Recover saved order only. Never infer relevance, missing results or timing."""
    candidates = research_candidates(root)
    changed = 0
    for index, original in enumerate(data.get('samples', [])):
        sample = {**original, 'metadata': dict(original.get('metadata') or {})}
        if sample.get('retrieved_ids') or not sample.get('retrieved_contexts'): continue
        contexts = sample['retrieved_contexts']
        if not all(isinstance(text, str) and text.strip() for text in contexts): continue
        ids = []
        for text in contexts:
            matches = [item for item in candidates if item['saved_context'] == text]
            ids.append(matches[0]['id'] if len(matches) == 1 else 'snapshot_'+hashlib.sha256(text.encode()).hexdigest())
        if len(ids) != len(set(ids)): continue  # Do not silently remove duplicate historical results.
        sample['retrieved_ids'] = ids
        sample.setdefault('metadata', {})['ranking_provenance'] = 'Recovered in saved context order; unmatched IDs identify historical text snapshots, not current documents.'
        data['samples'][index] = sample
        changed += 1
    return changed


def workspace_samples(module, root):
    root = Path(root)
    samples = []
    if module == 'comprehension':
        for path in sorted((root/'backend'/'Results').glob('*_summary.json'), key=lambda p: p.stat().st_mtime):
            data = load(path, {})
            for field in ('Case Title & Citation', 'Bench / Court', 'Date', 'Facts of the Case', 'Issues Framed', 'Arguments by Parties', "Court's Analysis / Reasoning", 'Final Decision (Ratio Decidendi)'):
                if field not in data: continue
                samples.append({'id': hashlib.md5(f'comp_{path.name}_{field}'.encode()).hexdigest()[:8], 'field': field, 'user_input': f"{data.get('Case Title & Citation',path.stem)}: {field}", 'response': str(data[field]), 'retrieved_contexts': [c['text'] for c in data.get('retrieved_chunks', []) if c.get('text')], 'captured_at': path.stat().st_mtime, 'metadata': {'result_file': path.name}})
    elif module == 'legal_qa':
        data = load(root/'Legal_QA'/'legal-qa-system'/'backend'/'qa_store.json', {})
        questions = {q.get('question_id'): q.get('question_text', '') for q in data.get('questions', [])}
        for answer in data.get('answers', []):
            chunks = bind_ids([dict(c) for c in answer.get('retrieved_chunks', []) if isinstance(c, dict) and c.get('chunk')])
            samples.append({'id': str(answer.get('answer_id') or answer.get('question_id')), 'record_kind':'answer', 'run_id':answer.get('evaluation_run_id') or answer.get('answer_id'), 'question_id':answer.get('question_id'), 'source_origin':answer.get('source_origin'), 'source_search':answer.get('source_search'), 'user_input': questions.get(answer.get('question_id'), ''), 'response': '\n\n'.join(str(answer.get(k) or '') for k in ('conclusion','legal_reasoning')).strip(),
                            'retrieved_contexts': [c['chunk'] for c in chunks if c.get('chunk')],
                            **({'retrieved_ids': [c['chunk_id'] for c in chunks]} if chunks and all(c.get('chunk_id') for c in chunks) else {}), 'captured_at': answer.get('created_at', '')})
    elif module == 'summary':
        for path in sorted((root/'Legal_Summary'/'backend'/'history').glob('*.json'), key=lambda p: p.stat().st_mtime):
            data = load(path, {}); meta = data.get('metadata') or {}
            response = meta.get('summary') or data.get('one_page_summary_for_judges')
            if not response: continue
            samples.append({'id': str(data.get('id', path.stem)), 'user_input': f"Summarize {meta.get('case_title',path.stem)}", 'response': str(response), 'retrieved_contexts': [c['text'] for c in data.get('retrieved_chunks', []) if c.get('text')], 'captured_at': data.get('created_at', '')})
    elif module == 'agentic':
        try:
            from .agentic_samples import read_samples
        except ImportError:
            from agentic_samples import read_samples
        samples = read_samples(root)
    for path in sorted((root/'evaluation'/'records'/module).glob('*.json'), key=lambda p: p.stat().st_mtime):
        sample = load(path, {})
        if sample.get('id'): samples.append(sample)
    return samples


def merge_samples(existing, incoming):
    by_id = {str(s['id']): s for s in existing}
    changed = 0
    for sample in incoming:
        key = str(sample['id']); previous = by_id.get(key)
        if previous:
            observed_keys = ('record_kind', 'run_id', 'question_id', 'user_input', 'response', 'retrieved_ids', 'retrieved_contexts', 'used_chunk_ids', 'retrieval_latency_ms', 'acquisition',
                             'retrieval_recorded', 'retrieval_collection', 'recall_pool_request', 'retrieval_unit', 'workflow_latency_ms', 'answer_checks', 'execution_steps', 'workflow_status', 'source_origin', 'source_name', 'source_url',
                             'benchmark_eligible', 'eligibility_reason')
            if all(previous.get(k) == sample.get(k) for k in observed_keys):
                continue  # Keep benchmark references, labels, and source evidence intact.
            changed += 1
            if previous.get('response') != sample.get('response') or previous.get('retrieved_ids') != sample.get('retrieved_ids'):
                sample = {**sample, 'reference': '', 'relevance_labels': {}, 'judgments_complete': False,
                          'metadata': {**sample.get('metadata',{}), 'reference_type': 'missing', 'annotation_reset_reason': 'Output or retrieved ranking changed'}}
            else:
                sample = {**previous, **sample}
        else:
            changed += 1
            sample = {**sample, 'metadata': {**sample.get('metadata', {}), 'reference_type': sample.get('metadata', {}).get('reference_type', 'missing')}}
        by_id[key] = {**sample, 'scores': {}}
    return list(by_id.values()), changed
