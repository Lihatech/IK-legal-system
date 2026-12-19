import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from evaluation import api
from evaluation.capture import bind_ids, timed_retrieval
from evaluation.workspace_samples import merge_samples, workspace_samples, recover_research_rankings, research_candidates
from evaluation.quality_metrics import measured, retrieval


class IntegrationTests(unittest.TestCase):
    def test_research_rank_recovery_and_grading(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); folder = root/'rbackend'; folder.mkdir()
            text = 'Actual source text ' * 30
            (folder/'vector_metadata.json').write_text(json.dumps({'file1': {'filename': 'Source.pdf', 'text': text, 'analysis': {'summary': 'Saved summary'}}}))
            candidates = research_candidates(root)
            data = {'samples': [{'id': 'old', 'user_input': 'Question', 'retrieved_contexts': [candidates[0]['saved_context'], 'Historical external result'], 'reference': 'Keep reference'}]}
            self.assertEqual(recover_research_rankings(data, root), 1)
            sample = data['samples'][0]
            self.assertEqual(sample['retrieved_ids'][0], candidates[0]['id'])
            self.assertTrue(sample['retrieved_ids'][1].startswith('snapshot_'))
            self.assertNotIn('relevance_labels', sample)
            self.assertNotIn('retrieval_latency_ms', sample)
            self.assertEqual(recover_research_rankings(data, root), 0)
            datasets = root/'datasets'; datasets.mkdir()
            (datasets/'research.json').write_text(json.dumps(data))
            with patch.object(api, 'DATASET_DIR', datasets), patch.object(api, '_running_jobs', {}):
                client = TestClient(api.app)
                record = client.get('/api/eval/annotation/research/old').json()
                labels = dict(zip(sample['retrieved_ids'], [3, 0]))
                saved = client.put('/api/eval/annotation/research/old', json={'revision':record['revision'], 'retrieved_ids':sample['retrieved_ids'], 'relevance_labels':labels})
                self.assertEqual(saved.status_code, 200, saved.text)
                availability = client.get('/api/eval/targets/research?kind=retrieval').json()['samples'][0]['availability']
                self.assertTrue(availability['retrieval_rank_labels'])
                self.assertFalse(availability['retrieval_annotations'])

    def test_sync_preserves_annotation_and_invalidates_changed_output(self):
        old = {'id': 'a', 'response': 'same', 'reference': 'verified', 'metadata': {'reference_type': 'human_verified'}}
        merged, changed = merge_samples([old], [{'id': 'a', 'response': 'same'}])
        self.assertEqual(changed, 0); self.assertEqual(merged[0]['reference'], 'verified')
        merged, changed = merge_samples([old], [{'id': 'a', 'response': 'changed'}])
        self.assertEqual(changed, 1); self.assertEqual(merged[0]['reference'], '')

    def test_chunk_identity_and_capture_without_model_calls(self):
        a = bind_ids([{'case_name': 'Case A', 'chunk': 'Original text'}])
        b = bind_ids([{'case_name': 'Case A', 'chunk': 'Original text'}])
        self.assertEqual(a[0]['chunk_id'], b[0]['chunk_id'])
        with patch('evaluation.capture.record') as sink:
            @timed_retrieval('legal_qa')
            def search(query):
                return [{'case_name': 'Case A', 'chunk': 'Original text'}], 1
            result = search('question')
            self.assertEqual(result[0][0]['chunk_id'], a[0]['chunk_id'])
            self.assertGreaterEqual(sink.call_args.args[1]['retrieval_latency_ms'], 0)

    def test_precision_without_complete_pool(self):
        sample = {'retrieved_ids': ['a', 'b'], 'relevance_labels': {'a': 3, 'b': 0}}
        self.assertEqual(retrieval(sample, metrics=['precision_at_5'])['precision_at_5'], .2)
        with self.assertRaises(ValueError): retrieval(sample, metrics=['recall_at_5'])

    def test_measured_acquisition_and_workflow_are_not_inferred(self):
        self.assertEqual(measured({'acquisition': {'downloaded': 3, 'attempted': 4}}, 'retrieval_success_rate'), .75)
        with self.assertRaises(ValueError): measured({'acquisition': {'downloaded': 3}}, 'parsing_success')
        self.assertEqual(measured({'execution_steps': [{'status': 'completed'}, {'status': 'failed'}]}, 'execution_completion_rate'), .5)

    def test_all_module_catalogues_and_sync_api(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); datasets = root/'datasets'; results = root/'results'
            datasets.mkdir(); results.mkdir()
            with patch.object(api, 'DATASET_DIR', datasets), patch.object(api, 'RESULT_DIR', results), patch.object(api, '_running_jobs', {}), patch('workspace_samples.workspace_samples', return_value=[{'id': 's1', 'response': 'Actual output', 'user_input': 'question'}]):
                client = TestClient(api.app)
                catalog = client.get('/api/eval/catalog').json()
                self.assertTrue(all(catalog[module] for module in api.MODULES))
                self.assertTrue(all(m['supported'] for m in catalog['document_retrieval']))
                for module in api.MODULES:
                    self.assertEqual(client.post(f'/api/eval/sync/{module}').status_code, 200)
                    targets = client.get(f'/api/eval/targets/{module}?kind=generation').json()
                    self.assertEqual(targets['latest_id'], 's1')
                    self.assertFalse(targets['samples'][0]['availability']['reference'])

    def test_summary_reader_and_historical_qa_ranks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); folder = root/'Legal_Summary'/'backend'/'history'; folder.mkdir(parents=True)
            (folder/'s.json').write_text(json.dumps({'id':'s','metadata': {'case_title': 'Case', 'summary': 'Real summary'}}))
            self.assertEqual(workspace_samples('summary', root)[0]['response'], 'Real summary')
            folder = root/'Legal_QA'/'legal-qa-system'/'backend'; folder.mkdir(parents=True)
            (folder/'qa_store.json').write_text(json.dumps({'questions':[{'question_id':'q','question_text':'Question'}], 'answers':[{'answer_id':'a','question_id':'q','conclusion':'Answer','retrieved_chunks':[{'case':'Case','chunk':'Original text'}]}]}))
            self.assertEqual(len(workspace_samples('legal_qa', root)[0]['retrieved_ids']), 1)
