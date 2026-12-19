import unittest
from agentic_ai.citations import CitationRegistry
from agentic_ai.evidence import check_claims, citation_text


class CitationTests(unittest.TestCase):
    def test_expanded_commissioner_name_recovers_missing_page_evidence(self):
        pages = ["In Mohinder Singh Gill v. Chief Election Commr 27, this Court observed that natural justice protects fair procedure."]
        result = {"claims": [{"kind": "precedent", "name": "Mohinder Singh Gill v. Chief Election Commissioner", "text": "Mohinder Singh Gill v. Chief Election Commissioner", "year": "1978", "evidence": []}]}
        bound = CitationRegistry(pages).bind(result, inventory=True)
        self.assertEqual(len(bound["claims"]), 1)
        self.assertEqual(bound["claims"][0]["year"], "")
        self.assertEqual(bound["claims"][0]["evidence"][0]["page"], 1)
        self.assertEqual(check_claims(bound, pages), [])

    def test_unverifiable_inventory_reference_is_omitted_with_note(self):
        pages = ["This judgment mentions no such legal authority."]
        result = {"claims": [{"kind": "precedent", "name": "Invented Party v Unknown Respondent", "text": "Unverified authority", "year": "2000", "evidence": []}]}
        bound = CitationRegistry(pages).bind(result, inventory=True)
        self.assertEqual(bound["claims"], [])
        self.assertIn("could not be verified", bound["limitations"][0])

    def test_commissioner_alias_does_not_equate_different_offices(self):
        self.assertEqual(citation_text("Chief Election Commr."), citation_text("Chief Election Commissioner"))
        self.assertNotEqual(citation_text("Chief Election Commr."), citation_text("Chief Election Officer"))
    def test_inventory_does_not_repeat_unsupported_doctrinal_proposition(self):
        registry = CitationRegistry(["Example Corporation v Respondent (2001) 4 SCC 123"])
        result = {"claims": [{"kind": "precedent", "name": "Example Corporation v Respondent", "year": "2001", "text": "This precedent establishes a right that is not in source", "evidence": []}]}
        registry.bind(result, inventory=True)
        self.assertEqual(result["claims"][0]["text"], "Example Corporation v Respondent — (2001) 4 SCC 123")
    def test_flattened_numbered_footnotes_map_by_marker(self):
        pages = ["State Bank of 4 of 44 Patiala v SK Sharma2, hearing was discussed. The opinion cited AK Kraipak v Union of India3 and explained fairness.\n1996 (3) SCC 364 1969 (2) SCC 262 5 of 44"]
        registry = CitationRegistry(pages)
        self.assertEqual(registry.resolve("State Bank of Patiala v SK Sharma")["year"], "1996")
        self.assertEqual(registry.resolve("AK Kraipak v Union of India")["year"], "1969")  # complete printed-page group disambiguates it

    def test_british_and_indian_footnotes_do_not_shift(self):
        pages = ["24 of 44 Ridge v Baldwin26 is discussed. Mohinder Singh Gill v. Chief Election Commr 27 (for short Gill) is quoted. Swadeshi Cotton Mills v. Union of India28 is cited. [1964] AC 40 (1978) 1 SCC 405 (1981) 1 SCC 664 25 of 44"]
        registry = CitationRegistry(pages)
        self.assertEqual(registry.resolve("Ridge v. Baldwin")["citation"], "[1964] AC 40")
        self.assertEqual(registry.resolve("Mohinder Singh Gill v. Chief Election Commissioner")["citation"], "(1978) 1 SCC 405")
        self.assertEqual(registry.resolve("Swadeshi Cotton Mills v. Union of India")["citation"], "(1981) 1 SCC 664")
        result = registry.bind({"claims": [{"kind": "precedent", "name": "Ridge v. Baldwin", "text": "Ridge v. Baldwin", "year": "1978", "evidence": []}]}, inventory=True)
        self.assertEqual(check_claims(result, pages), [])

    def test_unrecognized_report_leaves_footnote_year_unverified(self):
        pages = ["Ridge v Baldwin26 is discussed. Mohinder Singh Gill v. Chief Election Commr 27 (for short Gill) is quoted. Swadeshi Cotton Mills v. Union of India28 is cited. [1964] QB 40 (1978) 1 SCC 405 (1981) 1 SCC 664 25 of 44"]
        self.assertEqual(CitationRegistry(pages).resolve("Ridge v. Baldwin")["year"], "")

    def test_numbering_gap_is_not_guessed(self):
        pages = ["Alpha v Beta26 is discussed. Gamma v Delta28 is cited. (1964) 1 SCC 40 (1981) 1 SCC 664 25 of 44"]
        self.assertEqual(CitationRegistry(pages).resolve("Alpha v Beta")["year"], "")

    def test_inline_report_and_wrong_year_replaced(self):
        pages = ["Example Corporation v Respondent (2001) 4 SCC 123. The event took place in 2003."]
        registry = CitationRegistry(pages)
        result = {"claims": [{"kind": "precedent", "name": "Example Corporation v Respondent", "year": "2003", "text": "Example Corporation v Respondent (2003) concerns this point", "evidence": []}]}
        registry.bind(result)
        self.assertEqual(result["claims"][0]["year"], "2001")
        self.assertNotIn("2003", result["claims"][0]["text"])

    def test_unrelated_year_is_never_adopted(self):
        registry = CitationRegistry(["Example Corporation v Respondent was discussed. Another Corporation v Someone (2003) 5 SCC 123."])
        self.assertEqual(registry.resolve("Example Corporation v Respondent")["year"], "")

    def test_conflicting_reports_leave_year_unverified(self):
        registry = CitationRegistry(["Example Corporation v Respondent (1996) 3 SCC 364", "Example Corporation v Respondent (2003) 5 SCC 123"])
        self.assertEqual(registry.resolve("Example Corporation v Respondent")["year"], "")
