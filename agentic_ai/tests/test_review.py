import unittest
from agentic_ai.review import assess_review


class ReviewTests(unittest.TestCase):
    def test_style_objection_does_not_block(self):
        verdict = {"issues": [{"category": "formatting", "reason": "Date and citation style differ"}], "warnings": ["Bench is missing"]}
        errors, warnings = assess_review(verdict, {}, {})
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 2)

    def test_material_error_must_anchor_claim_and_source(self):
        issue = {"category": "incorrect_disposition", "agent": "qa", "claim_index": 0, "source_passage_ids": ["p2s1"], "reason": "Claim says dismissed; order says allowed"}
        findings = {"qa": {"claims": [{"text": "Appeal dismissed"}]}}
        self.assertTrue(assess_review({"issues": [issue]}, findings, {"p2s1": {"quote": "Appeal allowed"}})[0])
        self.assertTrue(assess_review({"issues": [issue]}, findings, {})[0])

    def test_freeform_reviewer_response_is_not_silently_approved(self):
        self.assertTrue(assess_review({"passed": False, "errors": ["formatting"]}, {}, {})[0])
