import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from evaluation import api
from evaluation.project_references import attach_existing_references


class RealEvidenceWorkflowTests(unittest.TestCase):
    def test_reuse_existing_references_only_for_exact_questions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); data_dir = root/'evaluation'/'datasets'; data_dir.mkdir(parents=True)
            path = data_dir/'legal_qa.json'
            path.write_text(json.dumps({'metadata':{},'samples':[{'id':'q1','user_input':'Exact question','response':'output'}, {'id':'q2','user_input':'Different question','response':'output'}]}))
            with (root/'eval_results_Config_A.csv').open('w',newline='',encoding='utf-8') as file:
                writer = csv.DictWriter(file,fieldnames=['user_input','reference']); writer.writeheader(); writer.writerow({'user_input':'Exact question','reference':'Existing project answer'})
            self.assertEqual(attach_existing_references(root)['attached'],1)
            data = json.loads(path.read_text()); self.assertEqual(data['samples'][0]['reference'],'Existing project answer')
            self.assertNotIn('reference',data['samples'][1]); self.assertFalse(data['samples'][0]['metadata']['reference_provenance']['human_approved'])
            self.assertEqual(attach_existing_references(root)['attached'],0)

    def test_reference_passage_binding_and_named_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); datasets = root/'datasets'; datasets.mkdir(); results = root/'results'; results.mkdir()
            source = [{'id':'page1','document_id':'pdf1','filename':'original.pdf','page':3,'sha256':'real_source_hash','text':'Exact source passage'}]
            with patch.object(api,'DATASET_DIR',datasets), patch.object(api,'RESULT_DIR',results), patch.object(api,'_running_jobs',{}), patch('pdf_evidence.selected_passages',return_value=source):
                client=TestClient(api.app)
                self.assertEqual(client.post('/api/eval/import/legal_qa',json={'samples':[{'id':'q1','user_input':'Question','response':'Actual output'}]}).status_code,200)
                revision=client.get('/api/eval/annotation/legal_qa/q1').json()['revision']
                payload={'revision':revision,'reference':'Invented text','reference_passage_ids':['page1']}
                self.assertEqual(client.put('/api/eval/annotation/legal_qa/q1',json=payload).status_code,422)
                payload.update(reference='Exact source passage',reference_reviewed=True)
                self.assertEqual(client.put('/api/eval/annotation/legal_qa/q1',json=payload).status_code,422)
                payload['reviewer']='Named reviewer'
                self.assertEqual(client.put('/api/eval/annotation/legal_qa/q1',json=payload).status_code,200)
                saved=json.loads((datasets/'legal_qa.json').read_text())['samples'][0]
                self.assertEqual(saved['metadata']['reference_type'],'human_reviewed')
                self.assertEqual(saved['metadata']['reference_evidence'][0]['page'],3)
