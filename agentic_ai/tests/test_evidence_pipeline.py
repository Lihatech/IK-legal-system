import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agentic_ai.evidence import source_passages
from agentic_ai.evidence_pipeline import select_packets, reference_errors, correct_reference_fields
from agentic_ai.simple_document import DocumentGraph
from agentic_ai.graph_workflow import JudicialGraph


class FlowModel:
    def __init__(self, bad_reference=False, wrong_claim=False, correction_fails=False, unrelated_reference=False):
        self.bad_reference, self.wrong_claim = bad_reference, wrong_claim
        self.correction_fails, self.unrelated_reference = correction_fails, unrelated_reference
        self.extractions = self.repairs = self.protocol_calls = self.grades = 0
        self.calls = []

    def invoke(self, messages):
        system, data = messages[0][1], json.loads(messages[1][1])
        if system.startswith("EXTRACT"):
            self.calls.append("extract")
            self.extractions += 1
            assert {p["passage_id"] for p in data["pages"]} == {"p1s1", "p2s1"}
            result = {"answerability": "answered", "claims": [
                {"kind": "fact", "text": "Teachers were appointed in 1998.", "evidence": [{"passage_id": "p1s1"}]},
                {"kind": "final_order", "text": "The appeals are dismissed." if self.wrong_claim else "The appeals are allowed.",
                 "evidence": [{"passage_id": "p999s9" if self.bad_reference else "p2s1"}]}]}
        elif system.startswith("Correct source-reference FORMAT"):
            self.calls.append("protocol")
            self.protocol_calls += 1
            result = {"references": [{"id": item["id"], "passage_ids": ["p999s9" if self.correction_fails else "p1s1" if self.unrelated_reference else "p2s1"]} for item in data["items"]]}
        elif system.startswith("Grade EACH"):
            self.calls.append("verify")
            self.grades += 1
            result = {"grades": []}
            for item in data["claims"]:
                quotes = " ".join(e["quote"] for e in item["selected_evidence"])
                supported = "dismissed" not in item["claim"] and ("appeals" not in item["claim"] or "appeals are allowed" in quotes)
                result["grades"].append({"id": item["id"], "label": "supported" if supported else "contradicted", "reason": "The signed final order allows the appeals"})
        elif system.startswith("Repair failed"):
            self.calls.append("repair")
            self.repairs += 1
            assert [item["id"] for item in data["items"]] == ["document_assistant:1"]
            result = {"repairs": [{"id": item["id"], "claim": {"kind": "final_order", "text": "The appeals are allowed.", "evidence": [{"passage_id": "p999s9"}]}} for item in data["items"]]}
        else:
            raise AssertionError("No free-form response generation or unknown model call is allowed")
        return SimpleNamespace(content=json.dumps(result))


class EvidencePipelineTests(unittest.TestCase):
    def run_flow(self, model, graph_class=DocumentGraph, agent="document_assistant"):
        with tempfile.TemporaryDirectory() as folder:
            workflow = graph_class(model=model, checkpoint_path=Path(folder)/"check.sqlite")
            try:
                config = {"configurable": {"thread_id": "pipeline"}}
                state = {"request": "What happened?", "context": {}, "conversation_id": "pipeline", "plan": ["document_retrieval_agent", agent],
                         "pages": ["Teachers were appointed in 1998. Their appointments were challenged.", "The appeals are allowed. The cancellation order is set aside."],
                         "source": {"filename": "sample.pdf", "pages": 2}, "steps": [], "findings": {}, "errors": [], "attempts": 0}
                workflow.graph.update_state(config, state, as_node="resolve")
                result = workflow.graph.invoke(None, config)
                return result, workflow.response("doc_pipeline", result)
            finally:
                workflow.connection.close()

    def test_select_extract_verify_compose_order_without_extra_generation(self):
        model = FlowModel()
        state, response = self.run_flow(model)
        self.assertEqual(state["status"], "awaiting_review")
        self.assertEqual(model.calls, ["extract", "verify"])
        agents = [step["agent_name"] for step in state["steps"]]
        self.assertLess(agents.index("evidence_selector"), agents.index("document_assistant"))
        self.assertLess(agents.index("document_verifier"), agents.index("response_composer"))
        self.assertTrue(response.evidence_sources)
        self.assertEqual(response.diagnostics, {})

    def test_reference_format_correction_does_not_spend_semantic_retry(self):
        model = FlowModel(bad_reference=True)
        state, _ = self.run_flow(model)
        self.assertEqual(state["status"], "awaiting_review")
        self.assertEqual(state["attempts"], 1)
        self.assertEqual(model.calls, ["extract", "protocol", "verify"])
        claim = state["findings"]["document_assistant"]["claims"][1]
        self.assertEqual(claim["text"], "The appeals are allowed.")
        history = state["findings"]["document_assistant"]["protocol_history"][0]
        self.assertEqual(history["original_references"], [{"passage_id": "p999s9"}])
        self.assertEqual(history["returned_passage_ids"], ["p2s1"])

    def test_semantic_repair_then_reference_correction_preserves_supported_fact(self):
        model = FlowModel(wrong_claim=True)
        state, _ = self.run_flow(model)
        self.assertEqual(state["status"], "awaiting_review")
        self.assertEqual(model.calls, ["extract", "verify", "repair", "protocol", "verify"])
        self.assertEqual(state["attempts"], 2)
        self.assertEqual(state["findings"]["document_assistant"]["claims"][0]["text"], "Teachers were appointed in 1998.")
        self.assertNotIn("dismissed", state["report"])
        self.assertEqual(state["findings"]["document_assistant"]["repair_history"][0]["protocol_history"][0]["outcome"], "corrected")

    def test_repeated_bad_references_are_protocol_failure_not_missing_legal_evidence(self):
        model = FlowModel(bad_reference=True, correction_fails=True)
        state, response = self.run_flow(model)
        self.assertEqual(state["status"], "blocked")
        self.assertTrue(state["protocol_failed"])
        self.assertEqual(model.calls, ["extract", "protocol"])
        self.assertEqual(state["attempts"], 1)
        self.assertIn("undetermined", response.diagnostics["summary"])
        self.assertEqual(response.diagnostics["reference_protocols"][0]["returned_passage_ids"], ["p999s9"])
        self.assertFalse(any(step["agent_name"] == "response_composer" for step in state["steps"]))

    def test_valid_reference_to_unrelated_text_does_not_pass_verification(self):
        class UnrelatedModel(FlowModel):
            def invoke(self, messages):
                if messages[0][1].startswith("Repair failed"):
                    self.calls.append("repair")
                    self.repairs += 1
                    return SimpleNamespace(content=json.dumps({"repairs": [{"id": "document_assistant:1", "claim": {"kind": "answer", "text": "The appeals are allowed.", "evidence": [{"passage_id": "p1s1"}]}}]}))
                response = super().invoke(messages)
                if messages[0][1].startswith("EXTRACT"):
                    data = json.loads(response.content)
                    # A general answer does not get the final-order continuation
                    # expansion, so this fixture really contains unrelated text.
                    data["claims"][1]["kind"] = "answer"
                    return SimpleNamespace(content=json.dumps(data))
                return response
        model = UnrelatedModel(bad_reference=True, unrelated_reference=True)
        state, _ = self.run_flow(model)
        self.assertEqual(state["status"], "blocked")
        self.assertGreater(model.grades, 0)
        self.assertFalse(any(step["agent_name"] == "response_composer" for step in state["steps"]))

    def test_unverified_facts_cannot_be_composed(self):
        workflow = DocumentGraph.__new__(DocumentGraph)
        with self.assertRaises(ValueError):
            workflow.compose({"status": "running", "errors": []})

    def test_middle_query_evidence_and_concluding_pages_are_selected_before_extraction(self):
        pages = [f"Page {i} discusses ordinary procedure." for i in range(1, 61)]
        pages[24] = "The unique quartzite licensing issue is resolved here."
        pages[-1] = "FINAL ORDER. The appeals are allowed and the matters stand disposed of."
        catalogue = source_passages(pages)
        state = {"request": "Explain the quartzite licensing issue", "pages": pages, "plan": ["document_retrieval_agent", "legal_qa_agent"]}
        packet = select_packets(state, [{"passage_id": key, **value} for key, value in catalogue.items()])["legal_qa_agent"]
        ids = {item["passage_id"] for item in packet}
        self.assertIn("p25s1", ids)
        self.assertIn("p60s1", ids)
        for item in packet:
            self.assertEqual(item["quote"], catalogue[item["passage_id"]]["quote"])

    def test_structured_provider_schema_limits_source_ids_to_validated_packet(self):
        class StructuredModel(FlowModel):
            def bind(self, **kwargs):
                self.schema = kwargs["response_format"]
                return self
        model = StructuredModel()
        self.run_flow(model)
        self.assertEqual(model.schema["type"], "json_schema")
        schema = model.schema["json_schema"]["schema"]
        enum = schema["properties"]["claims"]["items"]["properties"]["evidence"]["items"]["properties"]["passage_id"]["enum"]
        self.assertEqual(set(enum), {"p1s1", "p2s1"})

    def test_full_judicial_workflow_also_selects_and_verifies_before_composition(self):
        class FullModel(FlowModel):
            def invoke(self, messages):
                if messages[0][1].startswith("Audit"):
                    data = json.loads(messages[1][1])
                    assert all("protocol_history" not in finding and "repair_history" not in finding for finding in data["findings"].values())
                    self.calls.append("audit")
                    return SimpleNamespace(content=json.dumps({"issues": [], "warnings": []}))
                return super().invoke(messages)
        model = FullModel(bad_reference=True)
        state, _ = self.run_flow(model, JudicialGraph, "case_processing_agent")
        self.assertEqual(state["status"], "awaiting_review")
        self.assertEqual(state["attempts"], 1)
        self.assertEqual(model.calls, ["extract", "protocol", "verify", "audit"])
        self.assertEqual(state["steps"][-1]["agent_name"], "response_composer")

    def test_malformed_references_are_reported_without_guessing_or_crashing(self):
        self.assertTrue(reference_errors({"evidence": [{"passage_id": {"invalid": True}}]}, {"p1s1"}))
        claim = {"kind": "fact", "text": "A fixed assertion", "evidence": [{"page": 1}]}
        corrected, history = correct_reference_fields(lambda *_: {"references": []}, [{"id": "a:0", "claim": claim, "candidates": [{"passage_id": "p1s1", "page": 1, "quote": "Source text"}]}])
        self.assertFalse(corrected)
        self.assertEqual(history[0]["original_references"], [{"page": 1}])
        self.assertEqual(history[0]["outcome"], "failed")
