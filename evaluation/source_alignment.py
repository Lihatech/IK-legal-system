"""Automatic output/source similarity; no reference answer or judge is used."""
import hashlib
import json
from context_coverage import statements, windows

DEFINITIONS = [
    ('source_alignment', 'Source Alignment', 'Output statements with a source passage above the cosine threshold. Similarity does not prove factual correctness.', 'aligned output statements / output statements'),
    ('source_coverage', 'Source Coverage', 'Saved source passages matched by the output. Summaries intentionally omit details; this is not completeness or recall.', 'matched source passages / saved source passages'),
    ('semantic_similarity', 'Semantic Similarity', 'Mean best cosine similarity between each output statement and saved source passages.', 'sum(best source cosine per output statement) / output statements'),
]


def parts(sample):
    # Generated text is the prediction being checked, never a reference answer.
    output = statements({'reference': sample.get('response')})
    claims = [window['text'] for text in output for window in windows({'retrieved_contexts':[text]})]
    passages = windows(sample)
    return claims, passages


def cache_key(sample):
    from cosine_metrics import MODEL
    return hashlib.sha256(json.dumps([MODEL, 'source-alignment-v1', sample.get('response'), sample.get('retrieved_contexts')], ensure_ascii=False).encode()).hexdigest()


def result(sample, threshold, payload):
    claims, passages = parts(sample)
    info = {'method':'Cosine comparison with saved PDF/source text. No reference answer or human review. Similarity is not factual verification.'}
    if not claims:
        return dict(info, reason='No generated output text was saved.')
    if not passages:
        return dict(info, reason='Original source text was not saved with this historical output. Process the source PDF again to capture it.')
    if payload is None:
        return dict(info, pending=True, reason='Calculating source alignment and coverage automatically…')
    rows = [{**row, 'aligned':row['similarity'] >= threshold} for row in payload['statements']]
    matched = sum(value >= threshold for value in payload['source_maxima'])
    return dict(info, metrics={'source_alignment':sum(row['aligned'] for row in rows)/len(rows),
        'source_coverage':matched/len(payload['source_maxima']),
        'semantic_similarity':sum(row['similarity'] for row in rows)/len(rows)},
        statements=rows, aligned=sum(row['aligned'] for row in rows), total=len(rows),
        source_matched=matched, source_total=len(payload['source_maxima']))
