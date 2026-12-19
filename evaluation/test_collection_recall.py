import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automatic_retrieval import AutomaticRetrieval
from cosine_metrics import calculate
from retrieval_corpus import text_id


class CollectionRecallTests(unittest.TestCase):
    def test_collection_embeddings_are_batched_and_persisted(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            service = AutomaticRetrieval(root, root/'cache.sqlite', ['qa'], lambda module: None)
            corpus = {'chunks': {text_id('a'): 'a', text_id('b'): 'b'}}
            with patch('cosine_metrics._model') as model, patch('cosine_metrics._embedding', return_value=[1, 0]):
                model.return_value.encode.return_value = np.array([[.8, .6], [0, 1]], dtype=np.float32)
                values = service.collection_scores('qa', 'Q', corpus, {})
                self.assertAlmostEqual(values[text_id('a')], .8)
                self.assertEqual(model.return_value.encode.call_count, 1)
                restarted = AutomaticRetrieval(root, root/'cache.sqlite', ['qa'], lambda module: None)
                restarted.collection_scores('qa', 'Q', corpus, {})
                self.assertEqual(model.return_value.encode.call_count, 1)

    def test_recall_counts_outside_top_five(self):
        contexts = ['a', 'b', 'c', 'd', 'e']
        scores = {text_id(str(i)): .8 for i in range(17)}
        scores.update({text_id(t): .8 for t in contexts[:3]})
        report = calculate([{'user_input': 'Q', 'retrieved_contexts': contexts}],
            scorer=lambda q, text: .8 if text in contexts[:3] else .1,
            corpus_lookup=lambda *args: {'scores': scores})
        row = report['questions'][0]
        self.assertAlmostEqual(row['metrics']['precision_at_5'], .6)
        self.assertAlmostEqual(row['metrics']['recall_at_5'], .15)
        self.assertAlmostEqual(row['metrics']['f1_at_5'], .24)

    def test_snapshot_invalidation_and_cached_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'qa.json').write_text(json.dumps({'samples': [{'id':'q', 'user_input':'Q', 'retrieved_contexts':['a']}]}))
            corpus = {'version':'v1', 'name':'test', 'chunks':{text_id('a'):'a', text_id('b'):'b'}}
            service = AutomaticRetrieval(root, root/'cache.sqlite', ['qa'], lambda module: None, scorer=lambda q,t: .8)
            with patch('automatic_retrieval.load_corpus', return_value=corpus):
                service.cycle()
                self.assertEqual(service.report('qa', .5)['questions'][0]['metrics']['recall_at_5'], .5)
                # Threshold changes use saved raw scores; zero denominator remains undefined.
                self.assertNotIn('recall_at_5', service.report('qa', .9)['questions'][0]['metrics'])
                corpus['version'] = 'v2'
                corpus['chunks'][text_id('c')] = 'c'
                self.assertEqual(service.report('qa', .5)['recall_pending_samples'], 1)
                service.cycle()
                self.assertAlmostEqual(service.report('qa', .5)['questions'][0]['metrics']['recall_at_5'], 1/3)
                corpus['chunks'].pop(text_id('a'))
                row = service.report('qa', .5)['questions'][0]
                self.assertNotIn('recall_at_5', row['metrics'])
                self.assertIn('do not match', row['recall_reason'])
