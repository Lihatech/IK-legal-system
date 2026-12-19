import json
import tempfile
import unittest
from pathlib import Path
from evaluation.quality_metrics import retrieval, generation, RETRIEVAL, GENERATION
from evaluation.deterministic_eval import run


class QualityMetricsTests(unittest.TestCase):
    def sample(self):
        return dict(retrieved_ids=['b', 'a', 'd', 'c', 'f'], relevance_labels={'a': 3, 'b': 0, 'c': 2, 'd': 0, 'f': 3, 'h': 2}, judgments_complete=True)

    def test_retrieval_example(self):
        scores = retrieval(self.sample())
        self.assertEqual(scores['precision_at_5'], .6)
        self.assertEqual(scores['recall_at_5'], .75)
        self.assertAlmostEqual(scores['f1_at_5'], 2/3)
        self.assertEqual(scores['mrr_at_5'], .5)
        self.assertEqual(scores['hit_rate_at_5'], 1)
        self.assertAlmostEqual(scores['map_at_5'], (.5+.5+.6)/4)
        self.assertGreater(scores['ndcg_at_5'], 0)
        self.assertLess(scores['ndcg_at_5'], 1)

    def test_duplicates_and_unknown_judgments_rejected(self):
        sample = self.sample(); sample['retrieved_ids'] = ['a', 'a']
        with self.assertRaises(ValueError): retrieval(sample)
        sample['retrieved_ids'] = ['unknown']
        with self.assertRaises(ValueError): retrieval(sample)

    def test_no_hits_and_short_results(self):
        sample = self.sample(); sample['retrieved_ids'] = ['b', 'd']
        self.assertTrue(all(value == 0 for value in retrieval(sample).values()))
        sample['retrieved_ids'] = ['a']
        self.assertEqual(retrieval(sample)['precision_at_5'], .2)

    def test_full_pool_ideal_penalizes_missed_relevant_chunks(self):
        sample = dict(retrieved_ids=['low'], relevance_labels={'low': 2, 'missed': 3}, judgments_complete=True)
        self.assertLess(retrieval(sample)['ndcg_at_5'], 1)

    def test_generation_identity_and_overlap(self):
        scores = generation({'response': 'The court granted bail.', 'reference': 'The court granted bail.'})
        self.assertTrue(all(value == 1 for value in scores.values()))
        scores = generation({'response': 'bail bail granted', 'reference': 'bail granted'})
        self.assertAlmostEqual(scores['token_precision'], 2/3)
        self.assertAlmostEqual(scores['token_f1'], .8)
        self.assertAlmostEqual(scores['rouge_l'], .8)
        self.assertEqual(scores['bleu'], 0)

    def test_worker_keeps_runs_separate_and_requires_no_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/'datasets').mkdir()
            data = {'metadata': {'reference_type': 'user_supplied'}, 'samples': [dict(id='one', response='court granted bail today', reference='court granted bail today', **self.sample())]}
            (root/'datasets'/'legal_qa.json').write_text(json.dumps(data))
            result = run('legal_qa', list(RETRIEVAL), root=root)
            self.assertEqual(result['metadata']['model_calls'], 0)
            result = run('legal_qa', list(GENERATION), root=root)
            self.assertNotIn('precision_at_5', result['aggregate'])
            self.assertEqual(result['aggregate']['bleu'], 1)
            self.assertEqual(len(result['samples']), 1)
