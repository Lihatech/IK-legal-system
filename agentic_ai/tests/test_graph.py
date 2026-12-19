import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agentic_ai.graph_workflow import JudicialGraph
from langgraph.types import Command


class FakeModel:
    def invoke(self, messages):
        if messages[0][1].startswith('Grade EACH'):
            payload = json.loads(messages[1][1])
            return SimpleNamespace(content=json.dumps({"grades": [{"id": c["id"], "label": "supported", "reason": "Exact final order"} for c in payload["claims"]]}))
        if messages[0][1].startswith('Audit'):
            return SimpleNamespace(content=json.dumps({"issues": [], "warnings": []}))
        quote = "The appeals are allowed and the Division Bench judgment is set aside."
        kind = 'principle' if 'Extract cited precedents' in messages[0][1] else 'final_order'
        return SimpleNamespace(content=json.dumps({"claims": [{"kind": kind, "text": quote, "evidence": [{"passage_id": "p1s1"}]}]}))


class GraphTests(unittest.TestCase):
    def test_insufficient_claims_exhaust_repair_and_never_reach_review(self):
        class InsufficientModel(FakeModel):
            def invoke(self, messages):
                if messages[0][1].startswith('Grade EACH'):
                    payload = json.loads(messages[1][1])
                    return SimpleNamespace(content=json.dumps({"grades": [{"id": c["id"], "label": "insufficient", "reason": "Selected quotation does not establish claim"} for c in payload["claims"]]}))
                return super().invoke(messages)
        with tempfile.TemporaryDirectory() as directory:
            workflow = JudicialGraph(model=InsufficientModel(), checkpoint_path=Path(directory) / 'state.sqlite')
            config = {"configurable": {"thread_id": "insufficient-test"}}
            state = {"request": "summary", "conversation_id": "test", "plan": ["document_retrieval_agent", "case_processing_agent"], "pages": ["The appeals are allowed and the Division Bench judgment is set aside."], "source": {"filename": "test.pdf", "sha256": "test", "pages": 1}, "findings": {}, "steps": [], "attempts": 0, "errors": []}
            workflow.graph.update_state(config, state, as_node='resolve')
            result = workflow.graph.invoke(None, config)
            self.assertEqual(result['status'], 'blocked')
            self.assertEqual(result['attempts'], 2)
            self.assertFalse(workflow.graph.get_state(config).next)
            self.assertFalse(workflow.process_human_review('insufficient-test', 'approve')['success'])
            workflow.connection.close()

    def test_pause_approve_and_restart_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'state.sqlite'
            workflow = JudicialGraph(model=FakeModel(), checkpoint_path=db)
            config = {"configurable": {"thread_id": "offline-test"}}
            source = {"filename": "test.pdf", "sha256": "test", "pages": 1}
            state = {"request": "summary", "conversation_id": "test", "plan": ["document_retrieval_agent", "case_processing_agent", "reference_agent", "judgment_summarization_agent"], "pages": ["The appeals are allowed and the Division Bench judgment is set aside."], "source": source, "findings": {}, "steps": [], "attempts": 0, "errors": []}
            workflow.graph.update_state(config, state, as_node='resolve')
            result = workflow.graph.invoke(None, config)
            self.assertEqual(result['status'], 'awaiting_review')
            self.assertEqual(len(result['findings']), 3)
            workflow.connection.close()
            resumed = JudicialGraph(model=FakeModel(), checkpoint_path=db)
            review = resumed.process_human_review('offline-test', 'approve')
            self.assertTrue(review['success'])
            self.assertEqual(review['decision'], 'approved')
            self.assertFalse(resumed.process_human_review('offline-test', 'approve')['success'])
            resumed.connection.close()

    def test_missing_source_cannot_be_approved(self):
        with tempfile.TemporaryDirectory() as directory:
            workflow = JudicialGraph(model=FakeModel(), checkpoint_path=Path(directory) / 'state.sqlite')
            result = workflow.execute_workflow('summary', context_data={"file_path": "missing.pdf"})
            self.assertIn('blocked', result.final_response.lower())
            self.assertFalse(result.requires_approval)
            self.assertFalse(workflow.process_human_review(result.task_id, 'approve')['success'])
            workflow.connection.close()
