import json
import tempfile
import unittest
from pathlib import Path
from automatic_retrieval import AutomaticRetrieval
from module_reports import report
from context_coverage import coverage_key, coverage_result, statements
from retrieval_corpus import recorded_corpus, text_id


class ModuleReportTests(unittest.TestCase):
    def test_statement_coverage_threshold_and_reference_change(self):
        sample = {'reference':'First statement.\nSecond statement.', 'retrieved_contexts':['Source text.']}
        self.assertEqual(len(statements(sample)), 2)
        payload = [{'statement':'First statement.', 'similarity':.8}, {'statement':'Second statement.', 'similarity':.4}]
        self.assertEqual(coverage_result(sample, .5, payload)['value'], .5)
        self.assertEqual(coverage_result(sample, .3, payload)['value'], 1)
        self.assertNotEqual(coverage_key(sample), coverage_key(dict(sample, reference='Changed reference.')))
        self.assertNotIn('value', coverage_result({'response':'Do not use this as reference'}, .5, None))

    def test_module_specific_metrics_and_no_fabricated_references(self):
        sample = {'id':'1', 'user_input':'Case date', 'field':'Date', 'response':'2025-01-09', 'reference':'9 January 2025'}
        result = report('comprehension', [sample], .5, lambda sample: {'reason':'No source'})
        metrics = {m['id']:m['value'] for m in result['metrics']}
        self.assertEqual(metrics['exact_match'], 1)
        self.assertNotIn('precision_at_5', metrics)
        result = report('summary', [{'response':'An output without reference'}], .5, lambda sample: {'reason':'No reference'})
        self.assertTrue(all(m['value'] is None for m in result['metrics']))
        self.assertEqual(result['unavailable_samples'], 1)

    def test_acquisition_uses_real_counters_and_excludes_missing_indexing(self):
        sample = {'acquisition':{'downloaded':4, 'attempted':5, 'expected':5, 'cached':1, 'parsed':3, 'parse_attempts':4, 'metadata_present':12, 'metadata_expected':16}}
        result = report('document_retrieval', [sample], .5, lambda sample: {})
        metrics = {m['id']:m['value'] for m in result['metrics']}
        self.assertEqual(metrics['retrieval_success_rate'], .8)
        self.assertEqual(metrics['duplicate_rate'], .25)
        self.assertEqual(metrics['parsing_success'], .75)
        self.assertIsNone(metrics['indexing_success'])

    def test_background_coverage_persists_for_summary_and_agentic(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sample = {'id':'1', 'user_input':'Q', 'reference':'A supported statement.', 'retrieved_contexts':['Evidence text'], 'response':'A supported statement.'}
            for module in ('summary','agentic'):
                (root/f'{module}.json').write_text(json.dumps({'samples':[sample]}))
            service = AutomaticRetrieval(root, root/'cache.sqlite', ['summary','agentic'], lambda module: None, scorer=lambda q,t:.8)
            service.cycle()
            result = service.report('summary', .5)
            self.assertEqual(next(m['value'] for m in result['metrics'] if m['id']=='context_recall'), 1)
            self.assertEqual(next(m['value'] for m in result['metrics'] if m['id']=='rouge_l'), 1)
            self.assertEqual(service.report('agentic', .5)['questions'][0]['context_coverage']['value'], 1)

    def test_recorded_collection_retains_original_snapshot(self):
        result = recorded_corpus({'retrieval_collection':{'complete':True, 'items':[{'id':'a', 'text':'Original passage'}]}}, {'chunks':{}})
        self.assertIn(text_id('Original passage'), result['chunks'])
