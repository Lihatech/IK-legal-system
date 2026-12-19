"""Source provenance and run identity for reproducible benchmarks."""
import hashlib
import json
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def resolve_source(result_file, extracted, root):
    """Resolve recorded source or exact upload identifier; never guess by title."""
    root = Path(root).resolve()
    candidates = []
    recorded = extracted.get('_source_file')
    if recorded:
        path = Path(recorded)
        candidates.extend([path] if path.is_absolute() else [root / 'backend' / path, root / path])
    identifier = Path(result_file).name.removesuffix('_summary.json')
    candidates.extend([root / 'backend' / 'Uploads' / f'{identifier}.pdf', root / 'Uploads' / f'{identifier}.pdf'])
    for path in candidates:
        path = path.resolve()
        if path.is_relative_to(root) and path.is_file() and path.suffix.lower() == '.pdf':
            return path
    return None


def audit_sample(sample):
    provenance = sample.get('metadata', {}).get('provenance', {})
    reasons = []
    if provenance.get('source_binding') not in ('exact_file', 'recorded_source_text'):
        reasons.append('Source binding is unverified; rebuild using the original judgment file.')
    if not provenance.get('source_sha256'):
        reasons.append('Source fingerprint is missing.')
    if provenance.get('context_sha256') != digest(sample.get('retrieved_contexts', [])):
        reasons.append('Source context fingerprint is missing or changed.')
    if provenance.get('reference_sha256') != digest(sample.get('reference')):
        reasons.append('Reference fingerprint is missing or changed.')
    if provenance.get('reference_type') == 'auto_generated' and provenance.get('reference_generation') != 'completed':
        reasons.append('Reference generation did not complete successfully; regenerate references before scoring.')
    if not sample.get('retrieved_contexts'):
        reasons.append('Source evidence is missing.')
    return reasons


def recorded_source_text(extracted):
    """Recover text stored by process_cases, verifying its recorded fingerprint.

    This is the PDF extraction supplied to the model, not generated output.
    The legacy MD5 validates the original processor's first-1000-character ID;
    newly built samples additionally fingerprint the complete context with SHA256.
    """
    chunks = extracted.get('retrieved_chunks', [])
    if len(chunks) != 1 or not isinstance(chunks[0], dict):
        return None
    chunk = chunks[0]
    text = chunk.get('text', '')
    if not isinstance(text, str) or len(text.strip()) < 800:
        return None
    if not extracted.get('_source_file') or chunk.get('source') != extracted['_source_file']:
        return None
    if hashlib.md5(text[:1000].strip().encode()).hexdigest() != chunk.get('chunk_id'):
        return None
    return text


def audit_dataset(data):
    rejected = [{'id': sample.get('id'), 'field': sample.get('field'), 'reasons': audit_sample(sample)} for sample in data.get('samples', [])]
    rejected = [item for item in rejected if item['reasons']]
    return {'valid': bool(data.get('samples')) and not rejected, 'n_samples': len(data.get('samples', [])), 'rejected': rejected,
            'reference_type': data.get('metadata', {}).get('reference_type', 'unknown'), 'dataset_version': digest(data)}
