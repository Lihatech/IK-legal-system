import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from agentic_ai.simple_document import DocumentGraph, wants_judicial_brief, summary_coverage_errors


class Model:
    def __init__(self, missing=False, verified=True):
        self.missing, self.verified = missing, verified

    def invoke(self, messages):
        system, payload = messages[0][1], json.loads(messages[1][1])
        if system.startswith("Verify absence"):
            result = {"absent": self.verified}
        elif system.startswith("Grade EACH"):
            result = {"grades": [{"id": c["id"], "label": "supported"} for c in payload["claims"]]}
        elif self.missing:
            result = {"answerability": "not_specified", "claims": []}
        else:
            result = {"answerability": "answered", "claims": [{"kind": "answer", "text": "The agreement lasts twelve months.", "evidence": [{"passage_id": "p1s1"}]}]}
        return SimpleNamespace(content=json.dumps(result))


class DocumentTests(unittest.TestCase):
    def run_question(self, model, question):
        with tempfile.TemporaryDirectory() as directory:
            workflow = DocumentGraph(model=model, checkpoint_path=Path(directory)/"state.sqlite")
            try:
                config = {"configurable": {"thread_id": "doc_test"}}
                workflow.graph.update_state(config, {"request": question, "context": {}, "pages": ["The agreement lasts twelve months. Payment amounts are not included."], "source": {"filename": "agreement.pdf", "pages": 1}, "conversation_id": "demo", "plan": ["document_retrieval_agent", "document_assistant"], "findings": {}, "steps": [], "errors": [], "attempts": 0}, as_node="resolve")
                return workflow.graph.invoke(None, config)
            finally:
                workflow.connection.close()

    def test_simple_question_needs_no_final_disposition_or_references(self):
        result = self.run_question(Model(), "How long does the agreement last?")
        self.assertEqual(result["status"], "awaiting_review")
        self.assertIn("twelve months", result["report"])
        self.assertTrue(result["evidence_sources"])

    def test_verified_missing_information_is_answer_not_block(self):
        result = self.run_question(Model(missing=True), "What salary amount is specified?")
        self.assertEqual(result["status"], "awaiting_review")
        self.assertIn("not specified", result["report"])

    def test_uncertain_absence_cannot_be_approved(self):
        result = self.run_question(Model(missing=True, verified=False), "What salary amount is specified?")
        self.assertEqual(result["status"], "blocked")

    def test_route_simple_and_full_tasks_separately(self):
        self.assertFalse(wants_judicial_brief("Summarize this document in English"))
        self.assertFalse(wants_judicial_brief("According to this judgment, what salary amounts were awarded?"))
        self.assertTrue(wants_judicial_brief("Identify facts, issues, precedents and final decision; explain why no remand."))

    def run_summary_repair(self, repair_mode):
        class SummaryModel:
            def __init__(self):
                self.generations = 0
                self.repairs = 0
            def invoke(self, messages):
                system, payload = messages[0][1], json.loads(messages[1][1])
                bad = {"kind": "summary", "text": "The selection process was flawed due to a denial of a fair hearing.", "evidence": [{"passage_id": "p2s1"}]}
                if system.startswith("Grade EACH"):
                    # The procedural guard must still override an erroneous
                    # supported vote, before AND after targeted repair.
                    result = {"grades": [{"id": c["id"], "label": "supported"} for c in payload["claims"]]}
                elif system.startswith("Repair failed"):
                    self.repairs += 1
                    assert [item["id"] for item in payload["items"]] == ["judgment_summarization_agent:0"]
                    correction = {"kind": "ratio", "legal_event": "cancellation", "text": "The decision cancelling the appointments was vitiated by the denial of a hearing.", "evidence": [{"passage_id": "p2s1"}]}
                    result = {"repairs": [{"id": "judgment_summarization_agent:0", "claim": None if repair_mode == "omit" else bad if repair_mode == "wrong" else correction}]}
                else:
                    self.generations += 1
                    result = {"answerability": "answered", "claims": [bad, {"kind": "fact", "text": "School teachers were appointed in 1998.", "evidence": [{"passage_id": "p1s1"}]}]}
                return SimpleNamespace(content=json.dumps(result))
        model = SummaryModel()
        with tempfile.TemporaryDirectory() as directory:
            workflow = DocumentGraph(model=model, checkpoint_path=Path(directory)/"state.sqlite")
            try:
                config = {"configurable": {"thread_id": "summary_repair"}}
                workflow.graph.update_state(config, {"request": "Summarize this judgment", "context": {},
                    "pages": ["School teachers were appointed in 1998.", "The ex-parte decision to set aside the appellants selection stands vitiated. The cancellation occurred without a fair hearing. The appeals are allowed."],
                    "source": {"filename": "judgment.pdf", "pages": 2}, "conversation_id": "repair",
                    "plan": ["document_retrieval_agent", "judgment_summarization_agent"], "findings": {}, "steps": [], "errors": [], "attempts": 0}, as_node="resolve")
                state = workflow.graph.invoke(None, config)
                return state, model
            finally:
                workflow.connection.close()

    def test_focused_summary_repairs_only_failed_claim_and_regrades(self):
        state, model = self.run_summary_repair("correct")
        self.assertEqual(state["status"], "awaiting_review")
        self.assertEqual(model.generations, 1)
        self.assertEqual(model.repairs, 1)
        self.assertEqual(state["attempts"], 2)
        self.assertIn("decision cancelling the appointments", state["report"])
        self.assertIn("School teachers were appointed in 1998.", state["report"])
        self.assertEqual(state["claim_grades"]["judgment_summarization_agent:0"]["label"], "supported")

    def test_repair_cannot_repeat_the_semantic_reversal(self):
        state, model = self.run_summary_repair("wrong")
        self.assertEqual(state["status"], "blocked")
        self.assertIn("confuses selection", state["report"])
        self.assertEqual(model.repairs, 1)

    def test_failed_verification_stays_failed_in_activity_history(self):
        workflow = DocumentGraph.__new__(DocumentGraph)
        workflow.progress = {}
        state = {"context": {"_job_id": "history"}}
        workflow.mark_progress(state, "Checking document answer and source support")
        workflow.finish_progress(state, "failed", "A claim needs repair")
        workflow.mark_progress(state, "Repairing failed document claims")
        events = workflow.progress["history"]["events"]
        self.assertEqual(events[0]["status"], "failed")
        self.assertEqual(events[0]["detail"], "A claim needs repair")
        self.assertEqual(events[1]["status"], "running")

    def test_repair_cannot_silently_drop_the_requested_answer(self):
        state, _ = self.run_summary_repair("omit")
        self.assertEqual(state["status"], "blocked")
        self.assertIn("could not support every requested assertion", state["report"])

    def test_automatic_summary_uses_the_same_agent_as_legacy_manual_selection(self):
        workflow = DocumentGraph.__new__(DocumentGraph)
        request = "Summarize Krishnadatt Awasthy vs State of M.P., decided on 29 January 2025."
        automatic = workflow.plan({"request": request, "context": {}})
        manual = workflow.plan({"request": request, "context": {"selected_agents": ["judgment_summarization_agent"]}})
        self.assertEqual(automatic["plan"], manual["plan"])

    def test_judgment_summary_needs_more_than_an_introduction(self):
        state = {"request": "Summarize this judgment", "plan": ["document_retrieval_agent", "judgment_summarization_agent"],
                 "pages": ["IN THE SUPREME COURT OF INDIA JUDGMENT " + "Background facts. "*140],
                 "findings": {"judgment_summarization_agent": {"claims": [{"kind": "summary", "text": "This case concerns appointments."}]}}}
        errors = summary_coverage_errors(state)
        self.assertIn("expand the introduction", errors[0])
        self.assertIn("actual final disposition", errors[0])

    def test_explicit_one_sentence_summary_and_nonjudicial_sources_are_supported(self):
        state = {"request": "Summarize in one sentence", "plan": ["document_retrieval_agent", "judgment_summarization_agent"],
                 "pages": ["IN THE SUPREME COURT OF INDIA JUDGMENT " + "Background facts. "*140],
                 "findings": {"judgment_summarization_agent": {"claims": [{"kind": "final_order", "text": "The appeals are allowed."}]}}}
        self.assertEqual(summary_coverage_errors(state), [])
        state.update(request="Summarize this contract", pages=["This service agreement concerns support and invoicing. "*80])
        state["findings"]["judgment_summarization_agent"]["claims"] = [{"kind": "fact", "text": text} for text in ("Annual support.", "Monthly invoicing.", "Written termination notice.")]
        self.assertEqual(summary_coverage_errors(state), [])

    def test_incomplete_summary_gets_a_coverage_retry_instead_of_a_noop_claim_repair(self):
        class CoverageModel:
            def __init__(self): self.generations = 0
            def invoke(self, messages):
                system, payload = messages[0][1], json.loads(messages[1][1])
                if system.startswith("Grade EACH"):
                    result = {"grades": [{"id": c["id"], "label": "supported"} for c in payload["claims"]]}
                elif system.startswith("Repair failed"):
                    raise AssertionError("Supported but incomplete summaries need missing content, not claim repair")
                else:
                    self.generations += 1
                    claims = [{"kind": "fact", "text": "School teachers were appointed in 1998.", "evidence": [{"passage_id": "p1s1"}]}]
                    if self.generations > 1:
                        assert any("summary coverage incomplete" in error for error in payload["repair_errors"])
                        claims += [{"kind": "issue", "text": "Whether appointments could be cancelled without a hearing?", "evidence": [{"passage_id": "p1s1"}]},
                                   {"kind": "final_order", "text": "The appeals are allowed and the Division Bench judgment is set aside.", "evidence": [{"passage_id": "p2s1"}]}]
                    result = {"answerability": "answered", "claims": claims}
                return SimpleNamespace(content=json.dumps(result))
        model = CoverageModel()
        with tempfile.TemporaryDirectory() as directory:
            workflow = DocumentGraph(model=model, checkpoint_path=Path(directory)/"coverage.sqlite")
            try:
                config = {"configurable": {"thread_id": "coverage"}}
                state = {"request": "Summarize this judgment", "context": {}, "conversation_id": "coverage", "plan": ["document_retrieval_agent", "judgment_summarization_agent"],
                         "pages": ["IN THE SUPREME COURT OF INDIA JUDGMENT. School teachers were appointed in 1998. The issue is whether appointments could be cancelled without a hearing. " + "Background procedural history. "*90,
                                   "The appeals are allowed and the Division Bench judgment is set aside."],
                         "source": {"filename": "judgment.pdf", "pages": 2}, "steps": [], "findings": {}, "attempts": 0, "errors": []}
                workflow.graph.update_state(config, state, as_node="resolve")
                result = workflow.graph.invoke(None, config)
                self.assertEqual(result["status"], "awaiting_review")
                self.assertEqual(model.generations, 2)
                self.assertEqual(len(result["evidence_sources"]), 3)
                self.assertIn("The appeals are allowed", result["report"])
            finally:
                workflow.connection.close()
