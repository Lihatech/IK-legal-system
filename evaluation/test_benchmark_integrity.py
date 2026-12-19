import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation.benchmark_integrity import audit_dataset, digest, resolve_source
from evaluation.extraction_metrics import compare


class BenchmarkIntegrityTests(unittest.TestCase):
    def test_legacy_mismatched_samples_are_blocked(self):
        audit = audit_dataset({'samples': [{'id': 'wrong', 'reference': 'another case', 'retrieved_contexts': ['unrelated']}]})
        self.assertFalse(audit['valid'])

    def test_context_changes_invalidate_provenance(self):
        sample = {'reference': 'reference', 'retrieved_contexts': ['source']}
        sample['metadata'] = {'provenance': {'source_binding': 'exact_file', 'source_sha256': 'hash', 'context_sha256': digest(['source']), 'reference_sha256': digest('reference')}}
        self.assertTrue(audit_dataset({'samples': [sample]})['valid'])
        sample['retrieved_contexts'] = ['changed']
        self.assertFalse(audit_dataset({'samples': [sample]})['valid'])

    def test_source_does_not_use_title_similarity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'backend' / 'Uploads').mkdir(parents=True)
            (root / 'backend' / 'Uploads' / 'different.pdf').write_bytes(b'pdf')
            self.assertIsNone(resolve_source('original_summary.json', {'Case Title & Citation': 'different'}, root))
            expected = root / 'backend' / 'Uploads' / 'original.pdf'
            expected.write_bytes(b'pdf')
            self.assertEqual(resolve_source('original_summary.json', {}, root), expected)

    def test_dates_and_court_names_are_field_matches(self):
        self.assertEqual(compare('29 January 2025', '2025-01-29', 'Date')['exact_match'], 1)
        self.assertEqual(compare('Supreme Court of India', 'High Court of India', 'Bench / Court')['extraction_f1'], 0)

    def test_runs_do_not_merge_scores(self):
        import evaluation.run_eval as runner
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / 'comprehension.json').write_text(json.dumps({'aggregate': {'old': .9}, 'metadata': {}, 'samples': []}))
            with patch.object(runner, 'RESULT_DIR', target), patch.object(runner, '_write_progress'):
                runner._save_result('comprehension', {}, {'new': .5}, [{'id': 'one', 'scores': {'new': .5}}], [])
            saved = json.loads((target / 'comprehension.json').read_text())
            self.assertEqual(saved['aggregate'], {'new': .5})
            self.assertEqual(saved['metadata']['valid_sample_counts'], {'new': 1})
            self.assertEqual(len(list((target / 'runs' / 'comprehension').glob('*.json'))), 2)
