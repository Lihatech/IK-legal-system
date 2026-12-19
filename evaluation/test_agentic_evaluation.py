import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agentic_ai.evaluation_capture import record_candidates
from agentic_samples import sample
from automatic_retrieval import AutomaticRetrieval
from cosine_metrics import calculate
from agentic_metrics import augment


class AgenticEvaluationTests(unittest.TestCase):
    def test_real_text_rank_and_timings_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = {'pages':['Actual first candidate text.'], 'source':{'url':'https://example.gov.in/a'}}
            selected = {'pages':['Actual selected evidence.'], 'source':{'url':'https://example.gov.in/b'}}
            with patch('agentic_ai.evaluation_capture.EVIDENCE_DB', root/'agentic_ai/runtime/evaluation_evidence.sqlite'):
                event = record_candidates([first, selected], selected, 'web', 425)
            task = {'request':'Q', 'workflow_status':'awaiting_review', 'latency_seconds':2.5,
                'execution_steps':[{'status':'completed','output_data':{'evaluation':event, 'source':selected['source']}}]}
            result = sample('a', task, root)
            self.assertEqual(result['retrieved_contexts'], ['Actual first candidate text.', 'Actual selected evidence.'])
            self.assertEqual(result['retrieval_latency_ms'], 425)
            self.assertEqual(result['workflow_latency_ms'], 2500)
            self.assertEqual(result['used_chunk_ids'], [event['candidate_documents'][1]['id']])
            self.assertTrue(result['retrieval_recorded'])

    def test_legacy_urls_are_unavailable_but_workflow_metrics_remain(self):
        with tempfile.TemporaryDirectory() as folder:
            task = {'request':'Q', 'workflow_status':'blocked', 'latency_seconds':0,
                'execution_steps':[{'status':'completed','output_data':{'accessed_sources':[
                    {'url':'https://example.gov.in/a','status':'attempting'},
                    {'url':'https://example.gov.in/a','status':'accessed'}]}}]}
            result = sample('a', task, folder)
            self.assertEqual(result['retrieved_contexts'], [])
            self.assertNotIn('retrieval_latency_ms', result)
            self.assertNotIn('workflow_latency_ms', result)
            report = augment(calculate([result], scorer=lambda *args:self.fail('Metadata must not be embedded')), [result])
            metrics = {m['id']:m['value'] for m in report['metrics']}
            self.assertIsNone(metrics['precision_at_5'])
            self.assertEqual(metrics['execution_completion_rate'], 1)
            self.assertEqual(metrics['source_access_success'], 1)
            self.assertEqual(metrics['workflow_block_rate'], 1)

    def test_missing_evidence_store_is_not_a_zero_search(self):
        event = {'version':1,'retrieval_recorded':True,'candidate_documents':[{'id':'missing','rank':1}]}
        with tempfile.TemporaryDirectory() as folder:
            result = sample('a', {'request':'Q','execution_steps':[{'output_data':{'evaluation':event}}]}, folder)
            self.assertFalse(result['retrieval_recorded'])
            self.assertEqual(calculate([result])['unavailable_samples'], 1)
