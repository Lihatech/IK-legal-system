import copy
import unittest

from agentic_ai.diagnostics import blocked_diagnostics
from agentic_ai.grounding import repair_findings
from agentic_ai.citations import CitationRegistry


SOURCE = "The decision cancelling the appointments without a hearing stands vitiated. The appeals are allowed."


class DiagnosticTests(unittest.TestCase):
    def state(self):
        return {"status": "blocked", "pages": [SOURCE], "source": {"filename": "judgment.pdf", "page_labels": {"1": "PDF page 1"}},
                "findings": {"qa": {"claims": [{"kind": "ratio", "text": "The selection was flawed due to a denial of a fair hearing.", "evidence": [{"page": 1, "passage_id": "p1s1", "quote": SOURCE}]}]}},
                "claim_grades": {"qa:0": {"label": "contradicted", "reason": "The source describes cancellation, not selection.", "check": "Procedural consistency rule"}},
                "steps": [], "attempts": 2, "errors": ["qa: claim 1 confuses selection with cancellation."]}

    def test_block_shows_exact_claim_reason_check_and_source_quote(self):
        diagnostic = blocked_diagnostics(self.state())
        claim = diagnostic["claims"][0]
        self.assertEqual(claim["number"], 1)
        self.assertEqual(claim["reason"], "The source describes cancellation, not selection.")
        self.assertEqual(claim["check"], "Procedural consistency rule")
        self.assertEqual(claim["evidence"][0]["quote"], SOURCE)
        self.assertEqual(claim["evidence"][0]["label"], "PDF page 1")
        self.assertFalse(diagnostic["repair_attempted"])

    def test_repair_records_actual_before_after_and_candidate_evidence(self):
        state = self.state()
        def repair(system, payload):
            return {"repairs": [{"id": "qa:0", "claim": {"kind": "ratio", "text": "The cancellation without a hearing stands vitiated.", "evidence": [{"passage_id": "p1s1"}]}}]}
        revised = repair_findings(repair, state, CitationRegistry(state["pages"]))
        state["findings"] = revised
        state["steps"] = [{"agent_name": "claim_repair", "status": "completed"}]
        record = blocked_diagnostics(state)["repairs"][0]
        self.assertEqual(record["outcome"], "revised")
        self.assertIn("selection was flawed", record["original_claim"]["text"])
        self.assertIn("cancellation without a hearing", record["repaired_claim"]["text"])
        self.assertEqual(record["candidate_evidence"][0]["quote"], SOURCE)
        self.assertEqual(record["repaired_evidence"][0]["quote"], SOURCE)

    def test_omitted_claim_remains_available_in_repair_diagnostics(self):
        state = self.state()
        state["findings"] = repair_findings(lambda *_: {"repairs": [{"id": "qa:0", "claim": None}]}, state, CitationRegistry(state["pages"]))
        state["steps"] = [{"agent_name": "claim_repair", "status": "failed"}]
        diagnostic = blocked_diagnostics(state)
        self.assertTrue(diagnostic["repair_attempted"])
        self.assertEqual(diagnostic["claims"], [])
        self.assertEqual(diagnostic["repairs"][0]["outcome"], "omitted")
        self.assertTrue(diagnostic["repairs"][0]["notes"])

    def test_source_failure_does_not_invent_claims_or_a_repair(self):
        diagnostic = blocked_diagnostics({"status": "blocked", "errors": ["No sufficient source found"], "attempts": 0})
        self.assertEqual(diagnostic["claims"], [])
        self.assertEqual(diagnostic["repairs"], [])
        self.assertIn("No readable", diagnostic["summary"])
        self.assertEqual(diagnostic["source"]["filename"], "")

    def test_passed_result_has_no_stale_block_diagnostics(self):
        state = self.state()
        state["status"] = "awaiting_review"
        self.assertEqual(blocked_diagnostics(state), {})

    def test_claim_ten_error_does_not_match_claim_one(self):
        state = self.state()
        claim = {"kind": "fact", "text": "The appeals are allowed.", "evidence": [{"page": 1, "quote": SOURCE}]}
        state["findings"] = {"qa": {"claims": [copy.deepcopy(claim) for _ in range(11)]}}
        state["claim_grades"] = {}
        state["errors"] = ["qa: insufficient evidence for qa:10: The selected source does not support this claim."]
        diagnostic = blocked_diagnostics(state)
        self.assertEqual([claim["id"] for claim in diagnostic["claims"]], ["qa:10"])

    def test_malformed_evidence_does_not_hide_the_original_failure(self):
        state = self.state()
        state["findings"]["qa"]["claims"][0]["evidence"] = None
        diagnostic = blocked_diagnostics(state)
        self.assertEqual(diagnostic["claims"][0]["evidence"], [])
        self.assertEqual(diagnostic["errors"], state["errors"])
