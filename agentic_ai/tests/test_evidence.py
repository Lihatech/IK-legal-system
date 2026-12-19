import unittest
from agentic_ai.evidence import check_claims, source_passages, bind_evidence, expand_order_evidence


class EvidenceTests(unittest.TestCase):
    def test_unknown_repair_status_is_not_a_legal_claim_type(self):
        text = "The source contains a sufficiently long quoted statement."
        result = {"claims": [{"kind": "corrected", "text": text, "evidence": [{"page": 1, "quote": text}]}]}
        self.assertTrue(any("Invalid claim kind" in e for e in check_claims(result, [text])))
    def test_remand_evidence_includes_continuation_across_page(self):
        pages = ["The appointees had served for over twenty-five years and remanding would be", "an impractical exercise and unjust to the appointees. Appeals allowed."]
        result = bind_evidence({"claims": [{"kind": "remand", "text": "No remand", "evidence": [{"passage_id": "p1s1"}]}]}, source_passages(pages))
        self.assertIn(2, [e["page"] for e in result["claims"][0]["evidence"]])
    def test_passage_reference_binds_exact_quote_and_page(self):
        pages = ["Initial facts are stated here.", "The appeal is allowed by the court."]
        result = {"claims": [{"kind": "final_order", "evidence": [{"passage_id": "p2s1", "page": 1, "quote": "invented"}]}]}
        bound = bind_evidence(result, source_passages(pages))
        self.assertEqual(bound["claims"][0]["evidence"][0]["quote"], pages[1])
        self.assertEqual(check_claims(bound, pages, True), [])

    def test_invented_passage_id_blocks(self):
        result = {"claims": [{"kind": "fact", "evidence": [{"passage_id": "fake"}]}]}
        self.assertTrue(check_claims(bind_evidence(result, {}), ["Source text"]))

    def test_fabricated_quote_blocked(self):
        result = {"claims": [{"kind": "fact", "text": "Wrong case", "evidence": [{"page": 1, "quote": "This quotation was invented by the model"}]}]}
        self.assertTrue(check_claims(result, ["The actual document says something entirely different."]))

    def test_final_order_requires_concluding_evidence(self):
        text = "The appeals are allowed and Division Bench judgment set aside."
        result = {"claims": [{"kind": "final_order", "text": text, "evidence": [{"page": 1, "quote": text}]}]}
        self.assertTrue(check_claims(result, [text] * 10, True))
        result["claims"][0]["evidence"][0]["page"] = 10
        self.assertEqual(check_claims(result, [text] * 10, True), [])

    def test_wrong_citation_year_blocked(self):
        text = "State Bank of Patiala v SK Sharma (1996) 3 SCC 364"
        result = {"claims": [{"kind": "precedent", "name": "State Bank of Patiala v SK Sharma", "year": "1969", "evidence": [{"page": 1, "quote": text}]}]}
        self.assertTrue(any("Precedent year is absent" in error for error in check_claims(result, [text])))

    def test_embedded_report_page_marker_in_precedent(self):
        text = "State Bank of 4 of 44 Patiala v SK Sharma2 (1996) 3 SCC 364"
        result = {"claims": [{"kind": "precedent", "name": "State Bank of Patiala vs SK Sharma", "year": "1996", "evidence": [{"page": 1, "quote": text}]}]}
        self.assertEqual(check_claims(result, [text]), [])
        result["claims"][0]["year"] = "2000"
        self.assertTrue(check_claims(result, [text + " Commissioner order dated 2000"]))

    def test_wrong_reference_page_provides_repair_passage(self):
        pages = ["Dharampal Satyapal Ltd. v. Commissioner (2015) 8 SCC 519", "Other principles are discussed on this page."]
        result = {"claims": [{"kind": "precedent", "name": "Dharampal Satyapal Ltd.", "evidence": [{"page": 2, "quote": pages[1]}]}]}
        self.assertTrue(any("p1s1" in error for error in check_claims(result, pages)))

    def test_missing_final_order_blocked(self):
        self.assertTrue(check_claims({"claims": []}, ["Facts"], True))
