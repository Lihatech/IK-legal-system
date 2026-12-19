"""Reference-statement coverage estimates; never use the answer as its own reference."""
import hashlib
import json
import re

VERSION = 'reference-statements-windows-v1'


def statements(sample):
    explicit = sample.get('reference_claims')
    if isinstance(explicit, list) and explicit and all(isinstance(x, str) and x.strip() for x in explicit):
        return list(dict.fromkeys(x.strip() for x in explicit))
    reference = sample.get('reference')
    if not isinstance(reference, str) or not reference.strip():
        return []
    return list(dict.fromkeys(part.strip() for part in re.split(r'(?<=[.!?।])\s+|\n+', reference) if part.strip()))


def windows(sample):
    result = []
    for context_index, context in enumerate(sample.get('retrieved_contexts') or []):
        if not isinstance(context, str) or not context.strip():
            continue
        words = context.split()
        for start in range(0, len(words), 90):
            result.append({'text': ' '.join(words[start:start+120]), 'context_rank': context_index+1, 'word_offset': start})
            if start+120 >= len(words):
                break
    return result


def coverage_key(sample):
    from cosine_metrics import MODEL
    return hashlib.sha256(json.dumps([MODEL, VERSION, statements(sample), sample.get('retrieved_contexts') or []], ensure_ascii=False).encode()).hexdigest()


def reference_type(sample):
    return sample.get('metadata', {}).get('reference_type') or 'provided_reference_unverified'


def coverage_result(sample, threshold, payload):
    claims = statements(sample)
    info = {'reference_type': reference_type(sample), 'method': 'Cosine coverage of reference statements; similarity does not verify entailment or legal correctness.'}
    if not claims:
        return dict(info, reason='A supplied reference answer or reference statements are required. The generated answer is never substituted.')
    if not windows(sample):
        return dict(info, reason='Source context was not saved; reference coverage cannot be measured.')
    if payload is None:
        return dict(info, pending=True, reason='Reference-statement coverage is being calculated in the background.')
    rows = [{**row, 'covered': row['similarity'] >= threshold} for row in payload]
    covered = sum(row['covered'] for row in rows)
    return dict(info, value=covered/len(rows), covered=covered, total=len(rows), statements=rows)
