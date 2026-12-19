import unittest
from agentic_ai.grounding import assess_claim_grades, procedural_errors, repair_candidates, supported_subset, grade_claims, repair_findings
from agentic_ai.citations import CitationRegistry
from agentic_ai.brief import build_brief


class GroundingTests(unittest.TestCase):
    def test_semantic_rejection_overrides_supported_vote_and_is_omitted(self):
        pages = ["The ex-parte decision to set aside selection stands vitiated. The appeals are allowed."]
        findings = {"qa": {"claims": [{"kind": "final_order", "text": "Appeals allowed", "evidence": []}, {"kind": "issue", "text": "The selection is vitiated for violation of natural justice.", "evidence": []}]}}
        def vote_yes(system, payload):
            return {"grades": [{"id": c["id"], "label": "supported"} for c in payload["claims"]]}
        errors, grades = grade_claims(vote_yes, findings, pages)
        self.assertTrue(errors)
        self.assertEqual(grades["qa:1"]["label"], "contradicted")
        retained, errors, omitted = supported_subset(findings, grades, "final decision")
        self.assertFalse(errors)
        self.assertEqual(omitted, 1)
        self.assertEqual(len(retained["qa"]["claims"]), 1)

    def test_citation_inventory_can_use_name_and_footnote_excerpts(self):
        findings = {"reference_agent": {"claims": [{"kind": "precedent", "name": "State Bank of Patiala v SK Sharma", "verified_citation": "1996 (3) SCC 364", "text": "State Bank of Patiala v SK Sharma — 1996 (3) SCC 364", "evidence": [{"page": 1, "quote": "Relying on State Bank of Patiala v SK Sharma2 the court discussed hearing."}, {"page": 1, "quote": "The footnote reads 1996 (3) SCC 364 in the judgment."}]}]}}
        def must_not_call(system, payload):
            raise AssertionError("Reference existence is already source-verified")
        errors, grades = grade_claims(must_not_call, findings, ["Source"])
        self.assertFalse(errors)
        self.assertEqual(grades["reference_agent:0"]["label"], "supported")

    def test_corrected_status_alias_cannot_bypass_citation_registry(self):
        pages = ["Example Corporation v Respondent (1996) 3 SCC 364 is cited in this judgment."]
        original = {"kind": "precedent", "name": "Example Corporation v Respondent", "text": "Wrong description", "evidence": [{"passage_id": "p1s1", "page": 1, "quote": pages[0]}]}
        state = {"pages": pages, "findings": {"reference_agent": {"claims": [original]}}, "claim_grades": {"reference_agent:0": {"label": "insufficient"}}, "errors": []}
        def repair(system, payload):
            return {"repairs": [{"id": "reference_agent:0", "claim": {"kind": "corrected", "name": "Example Corporation v Respondent", "year": "2003", "text": "Unsupported doctrine in 2003", "evidence": [{"passage_id": "p1s1"}]}}]}
        result = repair_findings(repair, state, CitationRegistry(pages))
        claim = result["reference_agent"]["claims"][0]
        self.assertEqual(claim["kind"], "precedent")
        self.assertEqual(claim["year"], "1996")
        self.assertNotIn("Unsupported doctrine", claim["text"])
    def test_abstention_never_hides_missing_required_outcome(self):
        findings = {"qa": {"claims": [{"kind": "final_order", "text": "Appeal allowed"}, {"kind": "fact", "text": "Wrong fact"}]}}
        grades = {"qa:0": {"label": "supported"}, "qa:1": {"label": "insufficient"}}
        kept, errors, dropped = supported_subset(findings, grades, "final decision")
        self.assertFalse(errors)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept["qa"]["claims"]), 1)
        self.assertTrue(supported_subset(findings, grades, "facts and remand reasons")[1])
    def test_saved_semantic_reversals_are_rejected(self):
        pages = ["The ex-parte decision to set aside the appellants selection stands vitiated. The appeal is allowed."]
        findings = {"reference_agent": {"claims": [{"text": "The selection process was flawed due to a lack of adherence to natural justice principles."}]}, "legal_qa_agent": {"claims": [{"text": "The rule against bias must be adhered to at the original stage."}]}}
        self.assertEqual(len(procedural_errors(findings, pages)), 2)
        findings["reference_agent"]["claims"][0]["text"] = "The cancellation without hearing was procedurally defective."
        findings["legal_qa_agent"]["claims"][0]["text"] = "Audi alteram partem requires a hearing at the original stage."
        self.assertEqual(procedural_errors(findings, pages), [])

    def test_no_generic_rule_that_selection_cannot_be_flawed(self):
        findings = {"qa": {"claims": [{"text": "The selection process was flawed due to denial of a fair hearing."}]}}
        self.assertEqual(procedural_errors(findings, ["The selection was unlawful and is quashed."]), [])

    def test_framed_question_is_not_an_adverse_holding(self):
        findings = {"qa": {"claims": [{"kind": "issue", "text": "Whether the selection is vitiated for breach of natural justice?"}]}}
        self.assertEqual(procedural_errors(findings, ["The ex-parte decision to set aside selection stands vitiated."]), [])

    def test_saved_indirect_issue_is_not_misread_as_a_holding(self):
        text = "The central issue was whether the selection process was vitiated by bias and whether the principle of natural justice was violated."
        pages = ["The ex-parte decision to set aside selection stands vitiated. The first issue is whether the selection stands vitiated for violation of the rule against bias."]
        findings = {"judgment_summarization_agent": {"claims": [{"kind": "issue", "text": text, "evidence": [{"page": 1, "quote": pages[0]}]}]}}
        self.assertEqual(procedural_errors(findings, pages), [])
        def vote_supported(system, payload):
            return {"grades": [{"id": item["id"], "label": "supported"} for item in payload["claims"]]}
        errors, grades = grade_claims(vote_supported, findings, pages)
        self.assertEqual(errors, [])
        self.assertEqual(grades["judgment_summarization_agent:0"]["label"], "supported")

    def test_issue_label_alone_does_not_exempt_an_asserted_reversal(self):
        pages = ["The ex-parte decision to set aside selection stands vitiated."]
        for text in (
            "The selection process was vitiated because natural justice was violated.",
            "The central issue was whether the selection was vitiated by bias. The Court held the selection was invalid due to denial of a fair hearing.",
            "The central issue was whether the selection was vitiated by bias, but the Court held the selection was flawed due to denial of a fair hearing.",
            "The selection was invalid. There was a denial of a fair hearing. Whether bias was established?",
        ):
            with self.subTest(text=text):
                findings = {"qa": {"claims": [{"kind": "issue", "text": text}]}}
                self.assertTrue(procedural_errors(findings, pages))

    def test_indirect_issue_still_requires_source_entailment(self):
        findings = {"qa": {"claims": [{"kind": "issue", "text": "The central issue was whether the selection was vitiated by a denial of natural justice.", "evidence": [{"page": 1, "quote": "The document only concerns monthly rent."}]}]}}
        def unsupported(system, payload):
            return {"grades": [{"id": item["id"], "label": "insufficient", "reason": "The selected text does not establish the framed issue"} for item in payload["claims"]]}
        errors, grades = grade_claims(unsupported, findings, ["The ex-parte decision to set aside selection stands vitiated."])
        self.assertTrue(errors)
        self.assertEqual(grades["qa:0"]["label"], "insufficient")

    def test_grader_cannot_skip_claims_or_return_global_pass(self):
        items = [{"id": "qa:0", "agent": "qa"}, {"id": "qa:1", "agent": "qa"}]
        self.assertTrue(assess_claim_grades(items, {"passed": True})[0])
        self.assertTrue(assess_claim_grades(items, {"grades": [{"id": "qa:0", "label": "supported"}]})[0])
        self.assertTrue(assess_claim_grades(items, {"grades": [{"id": "qa:0", "label": "supported"}, {"id": "qa:0", "label": "supported"}]})[0])

    def test_irrelevant_real_quote_is_insufficient_not_supported(self):
        items = [{"id": "qa:0", "agent": "qa", "claim": "Appeal allowed", "selected_evidence": [{"quote": "A.K. Kraipak was cited"}]}]
        errors, _ = assess_claim_grades(items, {"grades": [{"id": "qa:0", "label": "insufficient", "reason": "Citation list does not establish outcome"}]})
        self.assertTrue(errors)

    def test_retrieval_finds_remand_evidence(self):
        pages = ["Parties alleged bias during selection.", "Remanding the matter after twenty-five years would be impractical and unjust."]
        self.assertIn("p2s1", repair_candidates("Remanding after twenty-five years is impractical", pages, k=1))

    def test_brief_deduplicates_and_keeps_quotes_separate(self):
        claim = {"kind": "final_order", "text": "The appeals were allowed.", "evidence": [{"page": 2, "quote": "The appeals stand allowed."}]}
        report, evidence = build_brief({"source": {"filename": "case.pdf"}, "findings": {"case_processing_agent": {"claims": [claim]}, "legal_qa_agent": {"claims": [claim]}}})
        self.assertEqual(report.count("The appeals were allowed."), 1)
        self.assertNotIn("The appeals stand allowed.", report)
        self.assertEqual(evidence["S1"]["excerpts"][0]["page"], 2)
