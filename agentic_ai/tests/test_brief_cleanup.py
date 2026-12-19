import unittest
from agentic_ai.brief import build_brief
from agentic_ai.reasoning import extract_hearing_reasoning
from agentic_ai.evidence import check_claims


def claim(kind, text):
    return {"kind": kind, "text": text, "evidence": [{"page": 1, "quote": text}]}


class BriefCleanupTests(unittest.TestCase):
    def test_duplicate_definitions_and_misclassified_principle(self):
        definitions = [claim("principle", "The principle of audi alteram partem ensures that no person is condemned unheard."), claim("principle", "Principle of natural justice - audi alteram partem"), claim("principle", "Nemo judex in causa sua ensures no person judges their own cause."), claim("statute", "The case referenced the principle of nemo judex causa sua, prohibiting a person judging their own cause.")]
        definitions[0]["kind"] = "ratio"
        report, evidence = build_brief({"source": {"filename": "case.pdf"}, "findings": {"reference_agent": {"claims": definitions}}})
        self.assertEqual(len(evidence), 2)
        self.assertNotIn("Statutes and precedents", report)

    def test_distinct_application_of_same_principle_is_retained(self):
        definitions = [claim("principle", "Audi alteram partem ensures a fair hearing."), claim("principle", "Audi alteram partem requires hearing at the original stage; revision does not generally cure its denial.")]
        _, evidence = build_brief({"source": {"filename": "case.pdf"}, "findings": {"case_processing_agent": {"claims": definitions}}})
        self.assertEqual(len(evidence), 2)

    def test_section_wording_is_disclosed_without_silent_rewrite(self):
        text = "Section 3 of Madhya Pradesh Panchayat (Appeal and Revision) Rules, 1995"
        report, evidence = build_brief({"source": {"filename": "case.pdf"}, "findings": {"reference_agent": {"claims": [claim("statute", text)]}}})
        self.assertIn("wording reproduced from the judgment", report)
        self.assertEqual(evidence["S1"]["claim"], text)

    def test_concluding_hearing_reasoning_is_verbatim_and_grounded(self):
        text = "67. Following discussion, it must be concluded that a defect at the initial stage cannot generally be cured at the appellate stage. Even in cases where full jurisdiction is available the Court may relegate it to the original stage. Therefore, the ex-parte decision to set aside the appellants selection stands vitiated."
        text = text.replace("generally be cured", "generally be\ncured")
        pages = ["Opening", "Discussion", text]
        claims = extract_hearing_reasoning(pages)
        self.assertEqual(len(claims), 2)
        self.assertEqual(check_claims({"claims": claims}, pages), [])
        for item in claims:
            self.assertIn(item["evidence"][0]["quote"], text)
        self.assertEqual(extract_hearing_reasoning(["Unrelated case with no such holding"]), [])
