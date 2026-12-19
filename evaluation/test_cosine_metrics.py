import unittest
from cosine_metrics import calculate


class CosineMetricsTests(unittest.TestCase):
    def test_per_question_threshold_and_macro_average(self):
        samples = [
            {'user_input': 'Q1', 'retrieved_contexts': ['a', 'b', 'c']},
            {'user_input': 'Q2', 'retrieved_contexts': ['c']},
            {'user_input': 'Q3', 'retrieved_contexts': [], 'retrieval_recorded': True, 'retrieved_ids': []},
        ]
        report = calculate(samples, threshold=0.5, scorer=lambda q, text: {'a': 0.8, 'b': 0.5, 'c': 0.2}[text])
        self.assertEqual(report['questions'][0]['relevant_count'], 2)
        self.assertAlmostEqual(report['questions'][0]['metrics']['precision_at_5'], 0.4)
        metrics = {m['id']: m for m in report['metrics']}
        self.assertAlmostEqual(metrics['precision_at_5']['value'], 0.4/3)
        self.assertAlmostEqual(metrics['hit_rate_at_5']['value'], 1/3)
        self.assertIsNone(metrics['recall_at_5']['value'])
        self.assertIsNone(metrics['f1_at_5']['value'])

    def test_missing_text_is_excluded_not_assumed_relevant(self):
        report = calculate([{'user_input': 'Q', 'retrieved_ids': ['a']}], scorer=lambda *args: 1)
        self.assertEqual(report['scored_samples'], 0)
        self.assertEqual(report['questions'][0]['status'], 'unavailable')

    def test_missing_history_is_not_a_zero_or_part_of_average(self):
        samples = [{'user_input': 'old', 'retrieved_contexts': []},
                   {'user_input': 'scored', 'retrieved_contexts': ['a']},
                   {'user_input': 'empty search', 'retrieval_recorded': True, 'retrieved_ids': [], 'retrieved_contexts': []}]
        report = calculate(samples, scorer=lambda *args: .8)
        self.assertEqual(report['questions'][0]['reason_code'], 'missing_retrieval_history')
        self.assertEqual(report['questions'][0]['metrics'], {})
        self.assertEqual(report['questions'][2]['metrics']['precision_at_5'], 0)
        precision = next(m for m in report['metrics'] if m['id'] == 'precision_at_5')
        self.assertEqual(precision['valid_samples'], 2)
        self.assertAlmostEqual(precision['value'], .1)
        self.assertEqual(report['unavailable_samples'], 1)

    def test_ndcg_uses_ideal_of_same_judged_pool(self):
        report = calculate([{'user_input': 'Q', 'retrieved_contexts': ['low', 'high']}], scorer=lambda q, text: float(text == 'high'))
        self.assertAlmostEqual(report['questions'][0]['metrics']['ndcg_at_5'], 1 / __import__('math').log2(3))
