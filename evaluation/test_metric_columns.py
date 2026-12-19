import unittest
from types import SimpleNamespace
import pandas as pd
from evaluation.run_eval import _result_column


class MetricColumnTests(unittest.TestCase):
    def test_factual_mode_suffix(self):
        metric = SimpleNamespace(name='factual_correctness', mode='f1')
        self.assertEqual(_result_column(pd.DataFrame({'factual_correctness(mode=f1)': [.8]}), metric), [.8])

    def test_plain_metric(self):
        self.assertEqual(_result_column(pd.DataFrame({'faithfulness': [.9]}), SimpleNamespace(name='faithfulness')), [.9])

    def test_wrong_mode_is_not_used(self):
        with self.assertRaisesRegex(ValueError, 'returned columns'):
            _result_column(pd.DataFrame({'factual_correctness(mode=recall)': [.8]}), SimpleNamespace(name='factual_correctness', mode='f1'))
