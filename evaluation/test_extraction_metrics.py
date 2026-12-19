import unittest
from evaluation.extraction_metrics import compare


class ExtractionMetricsTests(unittest.TestCase):
    def test_normalized_exact_match(self):
        self.assertEqual(compare('  Article 21 ', 'article 21')['exact_match'], 1)

    def test_partial_overlap_and_repetition(self):
        scores = compare('bail bail granted', 'bail granted')
        self.assertAlmostEqual(scores['extraction_precision'], 2 / 3)
        self.assertEqual(scores['extraction_recall'], 1)
        self.assertAlmostEqual(scores['extraction_f1'], .8)

    def test_structured_values(self):
        scores = compare(['Article 21', 'Section 302'], ['Article 21'])
        self.assertEqual(scores['extraction_precision'], .5)
        self.assertEqual(scores['extraction_recall'], 1)

    def test_missing_reference(self):
        with self.assertRaises(ValueError):
            compare('answer', '')

    def test_empty_prediction(self):
        self.assertEqual(compare('', 'reference')['extraction_f1'], 0)
