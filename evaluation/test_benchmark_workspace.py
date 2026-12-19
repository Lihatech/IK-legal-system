import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation import benchmarks as store


class BenchmarkWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name)/'benchmarks.sqlite'
        self.saved = [{'id': 'saved1', 'user_input': 'A legal question?', 'retrieved_ids': ['c2','c1','c3'],
                       'retrieved_contexts': ['Unrelated source','Direct evidence','Supporting evidence'],
                       'metadata': {'retrieval_config': {'method': 'actual saved vector search'}},
                       'retrieval_latency_ms': 12}]
        self.data = store.create('research','Real pilot','retrieval',['saved1'],self.saved,self.db)

    def action(self, action, **payload):
        self.data = store.mutate(self.data['id'],self.data['revision'],action,payload, self.saved,db_path=self.db)
        return self.data

    def review(self, reviewer, grades, submit=True):
        return self.action('review',question_id=self.data['queries'][0]['id'],reviewer=reviewer,grades=grades,submit=submit)

    def freeze_agreement(self):
        grades = {'c1':3,'c2':0,'c3':2}
        self.review('Reviewer A',grades); self.review('Reviewer B',grades)
        self.action('freeze',confirmed=True,note='Corpus v1; pooled candidates from saved actual searches.')
        return self.data['latest_version']['id']

    def test_two_reviews_resolution_and_immutable_version(self):
        first = {'c1':3,'c2':0,'c3':2}; second = dict(first,c1=2)
        self.review('Reviewer A',first)
        # Blind API responses do not expose another review or original ranking.
        view = store.public(self.data,'Reviewer B',True)
        self.assertEqual(view['queries'][0]['reviews'],{})
        self.assertNotIn('retrieved_ids',view['queries'][0]['samples'][0])
        self.review('Reviewer B',second)
        with self.assertRaisesRegex(ValueError,'resolve disagreements'):
            self.action('freeze',confirmed=True,note='Pooled v1')
        with self.assertRaisesRegex(ValueError,'why'):
            self.action('resolve',question_id=self.data['queries'][0]['id'],reviewer='Adjudicator',candidate_id='c1',grade=3,note='')
        self.action('resolve',question_id=self.data['queries'][0]['id'],reviewer='Adjudicator',candidate_id='c1',grade=3,note='Directly answers the question with source support.')
        self.action('freeze',confirmed=True,note='Pooled v1, known relevant set only.')
        version = store.versions(self.data['id'],self.db)[0]
        result = store.evaluate(version['latest_version']['id'],['precision_at_5','recall_at_5','mrr_at_5','ndcg_at_5'],db_path=self.db)
        self.assertEqual(result['aggregate']['precision_at_5'],.4)
        self.assertEqual(result['aggregate']['recall_at_5'],1)
        self.assertEqual(result['aggregate']['mrr_at_5'],.5)
        self.assertEqual(result['metadata']['model_calls'],0)
        with self.assertRaisesRegex(ValueError,'frozen'):
            self.review('Reviewer A',first)
        fingerprint = version['fingerprint']
        self.action('fork')
        self.review('Reviewer A',dict(first,c2=1),submit=False)
        self.assertEqual(store.versions(self.data['id'],self.db)[0]['fingerprint'],fingerprint)
        self.assertEqual(store.versions(self.data['id'],self.db)[0]['queries'][0]['reviews']['reviewer a']['grades'],first)
        self.assertEqual(len(store.runs(self.data['id'],self.db)),1)

    def test_new_results_are_not_silently_scored_as_irrelevant(self):
        version = self.freeze_agreement()
        new = {**self.saved[0],'id':'saved2','retrieved_ids':['new_chunk','c1']}
        qid = self.data['queries'][0]['id']
        with self.assertRaisesRegex(ValueError,'unjudged'):
            store.evaluate(version,['precision_at_5'],source='saved',sample_choices={qid:'saved2'},saved_samples=[new],db_path=self.db)
        self.assertEqual(store.runs(self.data['id'],self.db),[])
        new['retrieved_ids'] = ['c1','c3','c2']
        result = store.evaluate(version,['mrr_at_5'],source='saved',sample_choices={qid:'saved2'},saved_samples=[new],db_path=self.db)
        self.assertEqual(result['aggregate']['mrr_at_5'],1)
        self.assertEqual(result['metadata']['configurations'][0]['sample_id'],'saved2')

    def test_pool_changes_invalidate_submission_and_revision_conflicts(self):
        self.review('A',{'c1':3,'c2':0},False)
        with self.assertRaisesRegex(ValueError,'every candidate'):
            self.review('A',{'c1':3},True)
        self.review('A',{'c1':3,'c2':0,'c3':2})
        with self.assertRaisesRegex(ValueError,'another window'):
            store.mutate(self.data['id'],1,'fork',{},db_path=self.db)
        self.data = store.mutate(self.data['id'],self.data['revision'],'pool',{'question_id':self.data['queries'][0]['id']},pool=[{'id':'missed','text':'Real additional passage'}],db_path=self.db)
        self.assertFalse(self.data['queries'][0]['reviews']['a']['submitted'])
        self.assertNotIn('missed',self.data['queries'][0]['reviews']['a']['grades'])

    def test_generation_and_operational_benchmarks(self):
        samples = [{'id':'summary1','user_input':'Summarize Case A','response':'Correct summary','reference':'Unverified old reference'}]
        data = store.create('summary','Summary pilot','generation',['summary1'],samples,self.db)
        for name in ('Expert 1','Expert 2'):
            data = store.mutate(data['id'],data['revision'],'review',{'question_id':data['queries'][0]['id'],'reviewer':name,'reference':'Correct summary','submit':True},db_path=self.db)
        view = store.public(data,'Expert 2')
        self.assertNotIn('reference',view['queries'][0]['samples'][0])
        data = store.mutate(data['id'],data['revision'],'freeze',{'confirmed':True,'note':'Original PDF v1, two source-checked references.'},db_path=self.db)
        result = store.evaluate(data['latest_version']['id'],['token_f1'],db_path=self.db)
        self.assertEqual(result['aggregate']['token_f1'],1)
        measured = store.create('research','Latency','performance',['saved1'],self.saved,self.db)
        measured = store.mutate(measured['id'],measured['revision'],'freeze',{'confirmed':True,'note':'Actual recorded timing.'},db_path=self.db)
        result = store.evaluate(measured['latest_version']['id'],['mean_retrieval_latency_ms'],db_path=self.db)
        self.assertEqual(result['aggregate']['mean_retrieval_latency_ms'],12)

    def test_api_creates_from_saved_outputs_without_changing_dataset(self):
        from fastapi.testclient import TestClient
        from evaluation import api
        import benchmarks as api_store
        datasets = Path(self.directory.name)/'datasets'; datasets.mkdir()
        original = json.dumps({'samples':self.saved})
        (datasets/'research.json').write_text(original,encoding='utf8')
        original_connection = api_store.connection
        with patch.object(api,'DATASET_DIR',datasets), patch.object(api_store,'connection',side_effect=lambda *args,**kwargs: original_connection(self.db)):
            client = TestClient(api.app)
            saved = client.get('/api/eval/benchmarks/saved/research').json()['samples']
            self.assertEqual(saved[0]['id'],'saved1')
            created = client.post('/api/eval/benchmarks',json={'module':'research','kind':'retrieval','name':'API pilot','sample_ids':['saved1']})
            self.assertEqual(created.status_code,200,created.text)
            bid = created.json()['id']
            self.assertTrue(client.get(f'/api/eval/benchmarks/{bid}').json()['queries'])
            invalid = client.post(f'/api/eval/benchmarks/{bid}/actions',json={'action':'review','revision':1,'reviewer':'A','question_id':created.json()['queries'][0]['id'],'grades':{'c1':2.5}})
            self.assertEqual(invalid.status_code,422)
        self.assertEqual((datasets/'research.json').read_text(encoding='utf8'),original)


if __name__ == '__main__':
    unittest.main()
