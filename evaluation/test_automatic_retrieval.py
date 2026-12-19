import json
import tempfile
import unittest
import threading
from pathlib import Path
from automatic_retrieval import AutomaticRetrieval


class AutomaticRetrievalTests(unittest.TestCase):
    def test_import_continues_while_scoring_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = [{'id':'1', 'user_input':'Q1', 'retrieved_contexts':['one'], 'captured_at':'2026-12-04T10:00:00'}]
            scoring = threading.Event(); release = threading.Event(); imported = threading.Event()
            def sync(module):
                payload = list(source)
                temp = root/'qa.tmp'
                temp.write_text(json.dumps({'samples':payload}))
                temp.replace(root/'qa.json')
                if len(payload)==2:
                    imported.set()
            def scorer(*args):
                scoring.set(); release.wait(10)
                return .8
            service = AutomaticRetrieval(root, root/'scores.sqlite', ['qa'], sync, scorer=scorer, interval=.1)
            try:
                service.start()
                self.assertTrue(scoring.wait(5))
                source.append({'id':'2','user_input':'Q2','retrieved_contexts':['two'], 'captured_at':'2026-12-04T11:00:00'})
                service.import_wake.set()
                self.assertTrue(imported.wait(5), 'New records must import before scoring finishes')
                report = service.report('qa',.5)
                self.assertEqual(len(report['questions']),2)
                self.assertEqual(report['questions'][1]['captured_at'],'2026-12-04T11:00:00')
                self.assertFalse(release.is_set())
            finally:
                release.set(); service.stop()
                if service.thread: service.thread.join(3)
                if service.import_thread: service.import_thread.join(3)

    def test_incremental_cache_survives_restart_and_threshold_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'legal_qa.json'
            def save(text):
                path.write_text(json.dumps({'samples': [{'id': '1', 'user_input': 'Q', 'retrieved_contexts': [text]}]}))
            save('original')
            calls = []
            def score(q, text):
                calls.append(text)
                return 0.7
            service = AutomaticRetrieval(root, root/'scores.sqlite', ['legal_qa'], lambda module: None, scorer=score)
            self.assertEqual(service.report('legal_qa', 0.5)['pending_samples'], 1)
            service.cycle()
            self.assertEqual(service.report('legal_qa', 0.5)['scored_samples'], 1)
            service.cycle()
            self.assertEqual(calls, ['original'])
            restarted = AutomaticRetrieval(root, root/'scores.sqlite', ['legal_qa'], lambda module: None,
                scorer=lambda *args: self.fail('HTTP report must never call embedding model'))
            self.assertEqual(restarted.report('legal_qa', 0.8)['questions'][0]['relevant_count'], 0)
            save('changed')
            self.assertEqual(service.report('legal_qa', 0.5)['pending_samples'], 1)
            service.cycle()
            self.assertEqual(calls, ['original', 'changed'])

    def test_pending_question_does_not_hide_cached_question(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root/'qa.json'
            service = AutomaticRetrieval(root, root/'scores.sqlite', ['qa'], lambda module: None, scorer=lambda *args: 0.8)
            sample = {'user_input': 'Q', 'retrieved_contexts': ['cached']}
            path.write_text(json.dumps({'samples': [sample]}))
            service.cycle()
            path.write_text(json.dumps({'samples': [{'user_input': 'new Q', 'retrieved_contexts': ['pending']}, sample]}))
            report = service.report('qa', 0.5)
            self.assertEqual(report['pending_samples'], 1)
            self.assertEqual(report['scored_samples'], 1)
