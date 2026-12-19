import unittest
from agentic_ai.citations import CitationRegistry
from agentic_ai.grounding import repair_findings, supported_subset


class RepairProtocolTests(unittest.TestCase):
    def run_repair(self, response):
        pages = ["The appeal is allowed. The judgment records the appointment history and allegations."]
        claims = [{"kind": "final_order", "text": "The appeal is allowed.", "evidence": [{"page": 1, "quote": pages[0], "passage_id": "p1s1"}]}, {"kind": "fact", "text": "Unverified appointment history claim.", "evidence": []}]
        state = {"pages": pages, "findings": {"qa": {"claims": claims}}, "claim_grades": {"qa:0": {"label": "supported"}, "qa:1": {"label": "insufficient"}}, "errors": []}
        return repair_findings(lambda system, payload: response, state, CitationRegistry(pages))

    def test_missing_id_omits_only_failed_assertion(self):
        repaired = self.run_repair({"repairs": []})
        self.assertEqual(len(repaired["qa"]["claims"]), 1)
        self.assertEqual(repaired["qa"]["claims"][0]["kind"], "final_order")
        self.assertIn("missing or duplicate", repaired["qa"]["limitations"][0])
        self.assertTrue(supported_subset(repaired, {"qa:0": {"label": "supported"}}, "facts and final decision")[1])

    def test_duplicate_id_is_not_arbitrarily_selected(self):
        item = {"id": "qa:1", "claim": None}
        repaired = self.run_repair({"repairs": [item, item]})
        self.assertEqual(len(repaired["qa"]["claims"]), 1)

    def test_invalid_kind_is_omitted_with_reason(self):
        repaired = self.run_repair({"repairs": [{"id": "qa:1", "claim": {"kind": "invented_type", "text": "Unverified assertion", "evidence": [{"passage_id": "p1s1"}]}}]})
        self.assertEqual(len(repaired["qa"]["claims"]), 1)
        self.assertIn("invalid legal claim type", repaired["qa"]["limitations"][0])

    def test_outside_evidence_is_not_accepted(self):
        repaired = self.run_repair({"repairs": [{"id": "qa:1", "claim": {"kind": "fact", "text": "Unverified assertion", "evidence": [{"passage_id": "not-in-candidates"}]}}]})
        self.assertEqual(len(repaired["qa"]["claims"]), 1)
        self.assertIn("unauthorized evidence", repaired["qa"]["limitations"][0])

    def test_valid_partial_response_survives_unknown_extra_id(self):
        repaired = self.run_repair({"repairs": [{"id": "unknown", "claim": None}, {"id": "qa:1", "claim": {"kind": "fact", "text": "The judgment records appointment history.", "evidence": [{"passage_id": "p1s1"}]}}]})
        self.assertEqual(len(repaired["qa"]["claims"]), 2)
        self.assertEqual(repaired["qa"]["claims"][1]["evidence"][0]["page"], 1)
