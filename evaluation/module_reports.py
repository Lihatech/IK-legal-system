"""Automatic source similarity and recorded acquisition measurements."""
from statistics import mean
import math
from quality_metrics import measured
from source_alignment import DEFINITIONS

SCHEMAS = {
    'comprehension': DEFINITIONS + [
        ('field_presence', 'Field Presence', 'Whether the extracted field contains a value; does not establish accuracy.', '1 if field is populated, else 0')],
    'summary': DEFINITIONS,
    'document_retrieval': [
        ('retrieval_success_rate', 'Download Success Rate', 'Successful acquisitions, including cached files.', 'downloaded / attempted'),
        ('document_coverage', 'Document Coverage', 'Acquired share of the expected document batch.', 'downloaded / expected'),
        ('duplicate_rate', 'Duplicate / Cached-file Rate', 'Cached acquisitions among downloaded files; lower is not automatically worse.', 'cached / downloaded'),
        ('parsing_success', 'Text Extraction Success', 'Recorded text extraction success among known parse attempts.', 'parsed / parse_attempts'),
        ('metadata_completeness', 'Metadata Completeness', 'Populated required metadata fields.', 'metadata_present / metadata_expected'),
        ('indexing_success', 'Indexing Success', 'Successful indexing outcomes among recorded completed indexing attempts.', 'indexed / index_attempts')],
}


def report(module, samples, threshold, coverage_lookup, source_lookup=None):
    definitions = SCHEMAS[module]
    rows = []
    for index, sample in enumerate(samples):
        row = {'id': str(sample.get('id', index)), 'question': sample.get('user_input') or sample.get('field') or 'Saved output',
               'captured_at':sample.get('captured_at'),
               'metrics': {}, 'metric_reasons': {}, 'chunks': [], 'status': 'unavailable', 'acquisition': sample.get('acquisition')}
        if module == 'document_retrieval':
            for key, *_ in definitions:
                try:
                    if key == 'indexing_success':
                        counts = sample.get('acquisition') or {}
                        a, b = counts.get('indexed'), counts.get('index_attempts')
                        if not isinstance(a, (int,float)) or not isinstance(b, (int,float)) or not math.isfinite(a) or not math.isfinite(b) or not 0 <= a <= b or b <= 0:
                            raise ValueError('No completed indexing counters were recorded for this batch.')
                        row['metrics'][key] = a/b
                    else:
                        row['metrics'][key] = measured(sample, key)
                except ValueError as exc:
                    row['metric_reasons'][key] = str(exc)
        else:
            if module == 'comprehension':
                value = sample.get('response')
                row['metrics']['field_presence'] = float(bool(value and str(value).strip().casefold() not in ('n/a', 'not available', 'unknown')))
            from source_alignment import result
            alignment = source_lookup(sample) if source_lookup else result(sample, threshold, None)
            row['source_evidence'] = alignment
            row['metrics'].update(alignment.get('metrics', {}))
            if alignment.get('pending'):
                row['pending_metrics'] = [definition[0] for definition in DEFINITIONS]
            elif alignment.get('reason'):
                for key, *_ in DEFINITIONS:
                    row['metric_reasons'][key] = alignment['reason']
        if row.get('pending_metrics'):
            row.update(status='pending', reason='Calculating source similarity automatically…')
        elif row['metrics']:
            row['status'] = 'scored'
        else:
            row['reason'] = 'Source text, output or recorded execution measurements are missing. This record is excluded from the affected metric averages.'
        rows.append(row)
    metrics = []
    for key, label, description, formula in definitions:
        values = [row['metrics'][key] for row in rows if key in row['metrics']]
        metrics.append({'id':key, 'label':label, 'description':description, 'formula':formula, 'unit':'ratio',
            'value':mean(values) if values else None, 'valid_samples':len(values),
            'direction':'neutral' if key in ('duplicate_rate', 'source_coverage') else 'higher',
            'pending_samples':sum(key in row.get('pending_metrics', []) for row in rows),
            'actual_calculation':f'Sum of per-record scores {sum(values):.4f} / {len(values)} valid records = {mean(values):.4f}' if values else 'Calculating automatically…' if any(key in row.get('pending_metrics', []) for row in rows) else 'Required inputs are missing; inspect the per-record explanation.'})
    return {'mode':'acquisition' if module == 'document_retrieval' else 'extraction' if module == 'comprehension' else 'summary',
        'samples':len(rows), 'total_records':len(samples), 'scored_samples':sum(row['status']=='scored' for row in rows),
        'unavailable_samples':sum(row['status']=='unavailable' for row in rows), 'pending_samples':sum(row['status']=='pending' for row in rows),
        'questions':rows, 'metrics':metrics, 'threshold':threshold, 'collection':{}, 'recall_pending_samples':0,
        'method':('Recorded acquisition counters.' if module == 'document_retrieval' else 'Automatic cosine comparison of saved output statements with original saved PDF/source passages. No reference answer or human review. Source coverage is not factual correctness or completeness.')}
