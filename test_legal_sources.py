"""Offline checks for shared retrieval order; no network or model calls."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import legal_sources as sources


def doc(name):
    return {'pages':['Original judgment source text. ' * 10],
            'source':{'sha256':name * 64, 'filename':name, 'origin':'indian_kanoon', 'url':'https://indiankanoon.org/doc/123/'}}


class SourceOrderTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cache = patch.object(sources, 'CACHE', Path(self.folder.name))
        self.cache.start(); self.addCleanup(self.cache.stop)
        self.adapter = types.ModuleType('agentic_ai.acquisition')
        self.adapter.CACHE = Path(self.folder.name)/'vectors.sqlite'
        self.adapter.vector_candidates = Mock(return_value=([doc('a')], []))
        self.adapter.search_candidates = Mock(return_value=([], []))
        self.adapter.cache_source = Mock()
        self.modules = patch.dict('sys.modules', {'agentic_ai.acquisition':self.adapter})
        self.modules.start(); self.addCleanup(self.modules.stop)

    def test_local_evidence_skips_both_network_routes(self):
        with patch.object(sources, 'sufficient', return_value=True):
            result = sources.search('Named judgment')
        self.assertEqual(result['route'], 'vector_db')
        self.adapter.search_candidates.assert_not_called()

    def test_ik_is_tried_before_web_and_stops_on_support(self):
        self.adapter.vector_candidates.return_value = ([], [])
        self.adapter.search_candidates.side_effect = [([doc('b')], [])]
        with patch.object(sources, 'sufficient', return_value=True):
            result = sources.search('Named judgment')
        self.assertEqual(result['route'], 'indian_kanoon')
        self.assertEqual([call.args[1] for call in self.adapter.search_candidates.call_args_list], ['indian_kanoon'])
        self.assertEqual(sources.load_source(result['selected_id'])['pages'], doc('b')['pages'])

    def test_failed_ik_continues_to_web(self):
        self.adapter.search_candidates.side_effect = [RuntimeError('offline'), ([doc('c')], [])]
        with patch.object(sources, 'sufficient', return_value=True):
            result = sources.search('Named judgment', include_local=False)
        self.assertEqual(result['route'], 'web')
        self.assertEqual([call.args[1] for call in self.adapter.search_candidates.call_args_list], ['indian_kanoon','web'])

    def test_unsupported_sources_are_not_passed_to_generation(self):
        self.adapter.search_candidates.return_value = ([doc('b')], [])
        with patch.object(sources, 'sufficient', return_value=False):
            result = sources.search('Named judgment')
        self.assertFalse(result['success'])
        self.assertEqual(result['results'], [])
        with self.assertRaises(ValueError):
            sources.load_source('../not-a-source')


if __name__ == '__main__':
    unittest.main()
