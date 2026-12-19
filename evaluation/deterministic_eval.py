"""On-demand local scoring worker: no OpenAI, embeddings or Ragas imports."""
import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
try:
    from .quality_metrics import RETRIEVAL, GENERATION, LOCAL_METRICS, measured, retrieval, generation, bleu_counts, bleu_from_counts
    from .benchmark_integrity import digest
except ImportError:
    from quality_metrics import RETRIEVAL, GENERATION, LOCAL_METRICS, measured, retrieval, generation, bleu_counts, bleu_from_counts
    from benchmark_integrity import digest

ROOT = Path(__file__).resolve().parent


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def run(module, metrics, target='benchmark', sample_ids=(), fingerprint='', root=ROOT):
    root = Path(root)
    raw = json.loads((root/'datasets'/f'{module}.json').read_text(encoding='utf-8'))
    samples = [dict(sample, scores={}, errors={}) for index, sample in enumerate(raw['samples']) if not sample_ids or str(sample.get('id', index)) in sample_ids]
    if not samples:
        raise ValueError('No evaluation samples selected.')
    if not metrics or not set(metrics) <= set(LOCAL_METRICS):
        raise ValueError('Select implemented deterministic metrics only.')
    progress = {'status': 'running', 'phase': 'metrics', 'metrics': metrics, 'total': len(metrics), 'completed': [], 'failed': []}
    progress_path = root/'results'/'_progress'/f'{module}.json'
    def publish(**updates):
        progress.update(updates)
        progress['updated_at'] = datetime.now(timezone.utc).isoformat()
        write_json(progress_path, progress)
    aggregate, valid_counts = {}, {}
    cached = {}
    for metric in metrics:
        publish(current_metric=metric)
        for index, sample in enumerate(samples):
            if metric not in RETRIEVAL + GENERATION:
                try:
                    sample['scores'][metric] = measured(sample, metric)
                except ValueError as error:
                    sample['scores'][metric] = None
                    sample['errors'][metric] = str(error)
                continue
            kind = 'retrieval' if metric in RETRIEVAL else 'generation'
            key = (index, kind)
            if key not in cached:
                try:
                    cached[key] = retrieval(sample, metrics=[m for m in metrics if m in RETRIEVAL]) if kind == 'retrieval' else generation(sample)
                except ValueError as error:
                    cached[key] = str(error)
            scores = cached[key]
            sample['scores'][metric] = scores[metric] if isinstance(scores, dict) else None
            if isinstance(scores, str):
                sample['errors'][metric] = scores
        values = [s['scores'][metric] for s in samples if s['scores'][metric] is not None]
        valid_counts[metric] = len(values)
        aggregate[metric] = sum(values)/len(values) if values else None
        if metric == 'p95_retrieval_latency_ms' and values:
            ordered = sorted(values); position = .95*(len(ordered)-1)
            low = int(position); high = min(low+1, len(ordered)-1)
            aggregate[metric] = ordered[low] + (ordered[high]-ordered[low])*(position-low)
        if metric == 'bleu' and values:
            totals = [[0, 0] for _ in range(4)]
            clen = rlen = 0
            for sample in samples:
                if sample['scores'][metric] is None:
                    continue
                counts, a, b = bleu_counts(sample['response'], sample['reference'])
                clen += a; rlen += b
                for i, (hits, count) in enumerate(counts):
                    totals[i][0] += hits; totals[i][1] += count
            aggregate[metric] = bleu_from_counts(totals, clen, rlen)
        progress['completed' if values else 'failed'].append(metric)
        publish()
    publish(phase='saving', current_metric=None)
    run_id = uuid.uuid4().hex
    metadata = dict(raw.get('metadata', {}), run_id=run_id, n_samples=len(samples), run_timestamp=datetime.now(timezone.utc).isoformat(),
                    metrics_used=metrics, evaluation_target=target, request_fingerprint=fingerprint, evaluator_version='deterministic-v1',
                    judge_model=None, model_calls=0, dataset_version=digest(raw), valid_sample_counts=valid_counts,
                    reference_type=raw.get('metadata', {}).get('reference_type', 'unknown'))
    metadata['per_field_metrics'] = {field: {metric: sum(v)/len(v) if (v := [s['scores'][metric] for s in samples if s.get('field') == field and s['scores'][metric] is not None]) else None for metric in metrics} for field in sorted({s['field'] for s in samples if s.get('field')})}
    metadata['metric_failures'] = sorted({f'{metric}: {error}' for s in samples for metric, error in s['errors'].items()})
    metadata['target_sample_ids'] = [sample.get('id') for sample in samples]
    metadata['n_dataset_samples'] = len(raw['samples'])
    metadata['n_unselected_samples'] = len(raw['samples']) - len(samples)
    for sample in samples:
        sample['flag'] = 'unscored' if all(v is None for v in sample['scores'].values()) else 'ok'
    payload = dict(module=module, metadata=metadata, aggregate=aggregate, samples=samples, notes=[
        'All scores were computed locally. No AI judge or model API was called.',
        'Reference provenance is retained; AI-generated references are not human-verified ground truth.',
        'Retrieval: K=5; grades >=2 relevant; nDCG uses 2^grade-1 and the whole judged pool; AP denominator=total relevant items. Recall is relative to the declared complete candidate pool.',
        'Generation: NFKC, lowercase, whitespace normalization; punctuation retained as tokens. Token F1 and ROUGE-L F1 are macro means. BLEU is unsmoothed corpus BLEU-4; per-sample BLEU is diagnostic only.'
    ])
    history = root/'results'/'runs'/module
    history.mkdir(parents=True, exist_ok=True)
    latest = root/'results'/f'{module}.json'
    if latest.exists():
        previous = json.loads(latest.read_text(encoding='utf-8'))
        archived = history/f'prior_{digest(previous)[:16]}.json'
        if not archived.exists():
            write_json(archived, previous)
    write_json(history/f'{run_id}.json', payload)
    write_json(latest, payload)
    publish(status='done', phase='complete')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--module', required=True)
    parser.add_argument('--metrics', required=True)
    parser.add_argument('--target', default='benchmark')
    parser.add_argument('--sample-ids', default='')
    parser.add_argument('--request-fingerprint', default='')
    args = parser.parse_args()
    run(args.module, args.metrics.split(','), args.target, [item for item in args.sample_ids.split(',') if item], args.request_fingerprint)
