import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agentic_pools import AgenticPools, request_key
from automatic_retrieval import AutomaticRetrieval


class AgenticPoolTests(unittest.TestCase):
    def test_pool_recall_uses_outside_documents_and_cached_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            datasets = root/'evaluation/datasets'; datasets.mkdir(parents=True)
            service = AutomaticRetrieval(datasets, root/'scores.sqlite', ['agentic'], lambda m:None, scorer=lambda q,t:.8 if 'relevant' in t else .1)
            pools = service.pools
            seed = pools.put_document({'pages':['relevant seed'], 'source':{'url':'https://indiankanoon.org/doc/1/'}})
            outside = pools.put_document({'pages':['relevant outside'], 'source':{}})
            request = {'route':'indian_kanoon','query':'Q','seeds':[seed]}
            record = {'id':'q','user_input':'Q','retrieved_ids':[seed['id']], 'retrieved_contexts':['relevant seed'], 'retrieval_recorded':True, 'recall_pool_request':request}
            (datasets/'agentic.json').write_text(json.dumps({'samples':[record]}))
            calls = []
            def collect(req):
                calls.append(req)
                return {'scope':'candidate_pool','route':'indian_kanoon','version':'v1','name':'IK pool', 'partial':True,
                    'candidate_count':3,'readable_count':2,'failed_count':1, 'failures':[{'url':'x','reason':'timeout'}], 'documents':[seed,outside]}
            pools.collector = collect
            service.cycle()
            self.assertEqual(service.report('agentic',.5)['recall_pending_samples'], 1)
            pools.process_one()
            service.cycle()
            row = service.report('agentic',.5)['questions'][0]
            self.assertEqual(row['metrics']['recall_at_5'], .5)
            self.assertEqual(row['metrics']['precision_at_5'], .2)
            self.assertAlmostEqual(row['metrics']['f1_at_5'], 2*.5*.2/.7)
            self.assertTrue(row['corpus']['partial'])
            self.assertEqual(row['corpus']['failed_count'], 1)
            self.assertEqual(len(calls),1)
            self.assertFalse(pools.process_one())
            self.assertEqual(service.report('agentic',.9)['questions'][0]['corpus']['total_relevant'],0)
            restarted = AgenticPools(root)
            self.assertEqual(restarted.lookup(record)['readable_count'],2)

    def test_local_snapshot_enumerates_cached_documents_without_network(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pools = AgenticPools(root)
            seed = pools.put_document({'pages':['seed text'], 'source':{}})
            cache = root/'agentic_ai/runtime/retrieved_sources.sqlite'
            import sqlite3
            db = sqlite3.connect(cache)
            db.execute('CREATE TABLE sources (document TEXT)')
            db.execute('INSERT INTO sources VALUES (?)', (json.dumps({'pages':['outside text'],'source':{}}),))
            db.commit(); db.close()
            result = pools.collect({'route':'vector_db','query':'Q','seeds':[seed]})
            self.assertEqual(result['scope'],'local_collection')
            self.assertEqual(result['readable_count'],2)

    def test_pool_failure_is_saved_not_assumed_irrelevant(self):
        with tempfile.TemporaryDirectory() as folder:
            def fail(req): raise TimeoutError('offline')
            pools = AgenticPools(folder, collector=fail)
            request = {'route':'web','query':'Q','seeds':[{'id':'seed'}]}
            record = {'recall_pool_request':request}
            pools.enqueue([record]); pools.process_one()
            result = pools.lookup(record)
            self.assertEqual(result['pool_status'],'error')
            self.assertNotIn('chunks',result)
