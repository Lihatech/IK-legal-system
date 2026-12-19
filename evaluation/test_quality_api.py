import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from evaluation import api


class QualityApiTests(unittest.TestCase):
    def test_import_annotation_and_local_run_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); datasets = root/'datasets'; results = root/'results'
            datasets.mkdir(); results.mkdir()
            with patch.object(api, 'DATASET_DIR', datasets), patch.object(api, 'RESULT_DIR', results), patch.object(api, '_running_jobs', {}), patch.object(api, '_run_job') as job:
                client = TestClient(api.app)
                sample = {'id': 'Q1', 'user_input': 'question', 'response': 'court granted bail', 'reference': 'court granted bail'}
                self.assertEqual(client.post('/api/eval/import/legal_qa', json={'samples': [sample]}).status_code, 200)
                current = client.get('/api/eval/annotation/legal_qa/Q1').json()
                edit = {'revision': current['revision'], 'retrieved_ids': ['C2', 'C1'], 'relevance_labels': {'C1': 3, 'C2': 0, 'missed': 2}, 'judgments_complete': True}
                self.assertEqual(client.put('/api/eval/annotation/legal_qa/Q1', json=edit).status_code, 200)
                self.assertEqual(client.put('/api/eval/annotation/legal_qa/Q1', json=edit).status_code, 409)
                targets = client.get('/api/eval/targets/legal_qa').json()
                self.assertTrue(targets['benchmark_availability']['retrieval_annotations'])
                response = client.post('/api/eval/run/legal_qa', json={'metrics': ['precision_at_5', 'ndcg_at_5'], 'target': 'benchmark'})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(job.call_args.args[2].metrics, ['precision_at_5', 'ndcg_at_5'])

    def test_local_worker_selected_instead_of_ragas(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(api, 'RESULT_DIR', Path(directory)), patch.object(api.subprocess, 'run') as process:
                process.return_value.returncode = 0
                process.return_value.stdout = ''; process.return_value.stderr = ''
                api._run_job('comprehension', 'eval', api.EvaluationRunRequest(metrics=['token_f1', 'rouge_l']))
                self.assertTrue(process.call_args.args[0][1].endswith('deterministic_eval.py'))
