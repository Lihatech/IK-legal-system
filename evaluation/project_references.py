"""Reuse existing project references by exact question; never generate answers."""
import csv
import hashlib
import json
from pathlib import Path


def attach_existing_references(root):
    root = Path(root)
    path = root/'evaluation'/'datasets'/'legal_qa.json'
    if not path.exists(): return {'attached': 0, 'conflicts': 0}
    normalize = lambda text: ' '.join(text.casefold().split())
    candidates = {}
    for csv_path in sorted(root.glob('eval_results_Config_*.csv')):
        sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        with csv_path.open(encoding='utf-8', newline='') as source:
            for row_number, row in enumerate(csv.DictReader(source), 2):
                question, reference = row.get('user_input',''), row.get('reference','')
                if question.strip() and reference.strip():
                    candidates.setdefault(normalize(question), []).append({'reference': reference, 'file': csv_path.name, 'row': row_number, 'sha256': sha})
    data = json.loads(path.read_text(encoding='utf-8'))
    attached = conflicts = 0
    for sample in data.get('samples', []):
        if sample.get('reference'): continue
        options = candidates.get(normalize(sample.get('user_input','')), [])
        if not options: continue
        if len({item['reference'] for item in options}) != 1:
            conflicts += 1; continue
        sample['reference'] = options[0]['reference']
        sample.setdefault('metadata', {}).update(reference_type='existing_project_reference_unverified',
            reference_provenance={'method':'exact_question_match', 'sources':[{k:v for k,v in item.items() if k != 'reference'} for item in options], 'human_approved':False})
        attached += 1
    if attached:
        from .benchmark_integrity import digest
        from .deterministic_eval import write_json
        original = json.loads(path.read_text(encoding='utf-8'))
        write_json(root/'evaluation'/'datasets'/'history'/f'legal_qa_{digest(original)}.json', original)
        data.setdefault('metadata', {})['reference_type'] = 'mixed_existing_project_and_missing'
        write_json(path, data)
    return {'attached':attached, 'conflicts':conflicts}
