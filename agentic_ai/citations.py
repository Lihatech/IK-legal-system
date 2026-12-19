"""Conservative citation registry from inline reports and numbered footnotes.

No case-specific names/years. Unrecoverable or conflicting associations remain blank.
"""
import re
from agentic_ai.evidence import citation_text, citation_name_pattern, source_passages, normalize

REPORT = re.compile(r"[\[(]?(?P<year>(?:18|19|20)\d{2})[\])]?[ \t\r\n]*(?:\(?\d+\)?\s+)?(?:SCC(?:\s+OnLine)?|SCR|MP\s+WN|All\s+ER|WLR|AC)\s+\d+", re.I)
FOOTER = re.compile(r"\b\d+\s+of\s+\d+\b", re.I)
REFERENCE = re.compile(r"\b[A-Z][A-Za-z .&()'-]{0,120}\s+v(?:s|ersus)?\.?\s+[A-Z][A-Za-z .&()'-]{0,120}?(\d{1,2})(?=\s|[,;(.])")


class CitationRegistry:
    def __init__(self, pages):
        self.pages = pages
        self.passages = source_passages(pages)
        self.entries = {}

    def resolve(self, name):
        key = citation_text(name)
        if key in self.entries:
            return self.entries[key]
        candidates = []
        name_evidence = []
        if len(key) < 8:
            return {"name": name, "year": "", "evidence": []}
        pattern = citation_name_pattern(name)
        for page_number, raw in enumerate(self.pages, 1):
            # Replace embedded printed-page counters without shifting offsets.
            clean = FOOTER.sub(lambda m: " " * len(m.group()), raw)
            for match in pattern.finditer(clean):
                name_evidence.append({"page": page_number, "quote": raw[max(0, match.start()-30):min(len(raw), match.end()+150)]})
                start = match.end()
                footer = FOOTER.search(raw, start)
                end = min(footer.start() if footer else len(raw), start + 6500)
                tail = raw[start:end]
                reports = list(REPORT.finditer(tail))
                marker = re.match(r"\s*(\d{1,2})\b", tail)
                chosen = None
                offset = start
                # Citation printed immediately after name, optional footnote number.
                if reports and reports[0].start() < 25 and re.fullmatch(r"[\s\d,;:.]*", tail[:reports[0].start()]):
                    chosen = reports[0]
                elif marker:
                    # Use the complete original printed-page group, not only
                    # references following this case. Otherwise earlier notes
                    # shift the case/year association. Fail closed on gaps,
                    # unrecognized report formats or nonclustered citations.
                    previous = list(FOOTER.finditer(raw, 0, match.start()))
                    offset = previous[-1].end() if previous else 0
                    block = raw[offset:end]
                    block_reports = list(REPORT.finditer(block))
                    references = {int(m.group(1)) for m in REFERENCE.finditer(re.sub(r"\s+", " ", FOOTER.sub(" ", block)))}
                    ordered = sorted(references)
                    consecutive = ordered == list(range(ordered[0], ordered[-1]+1)) if ordered else False
                    clustered = all(re.fullmatch(r"[\s,;:.\d\[\]()]*", block[a.end():b.start()]) for a,b in zip(block_reports, block_reports[1:]))
                    if int(marker.group(1)) in references and consecutive and clustered and len(ordered) == len(block_reports):
                        chosen = block_reports[ordered.index(int(marker.group(1)))]
                if chosen:
                    quote_start = offset + chosen.start()
                    quote_end = offset + chosen.end()
                    evidence = [{"page": page_number, "quote": raw[max(0, quote_start-30):min(len(raw), quote_end+30)]}]
                    candidates.append({"name": name, "year": chosen.group("year"), "citation": chosen.group(), "evidence": evidence})
        years = {item["year"] for item in candidates}
        entry = candidates[0] if len(years) == 1 else {"name": name, "year": "", "evidence": []}
        # Citation year resolution may be ambiguous while identity is still
        # established. Keep exact name evidence independently from the year.
        entry["evidence"] = name_evidence[:2] + entry["evidence"]
        self.entries[key] = entry
        return entry

    def bind(self, result, inventory=False):
        retained = []
        for claim in result.get("claims", []):
            if claim.get("kind") != "precedent":
                retained.append(claim)
                continue
            entry = self.resolve(claim.get("name", ""))
            old_year = str(claim.get("year") or "")
            claim["year"] = entry["year"]
            claim["verified_citation"] = entry.get("citation", "")
            if inventory:
                # Citation presence and a cited authority's legal proposition are
                # different claims. References list only the source-verified identity.
                claim["text"] = claim.get("name", "")
                if entry.get("citation"):
                    claim["text"] += " — " + entry["citation"]
                # Narrow reference inventories to verified identity/citation
                # excerpts; do not preserve irrelevant or invalid model quotes.
                claim["evidence"] = list(entry["evidence"])
                if not any(citation_text(claim.get("name", "")) in citation_text(e["quote"]) for e in entry["evidence"]):
                    result.setdefault("limitations", []).append(f"Optional reference omitted because its identity could not be verified in the source: {claim.get('name', 'unnamed reference')}")
                    continue
            # Remove a generated year from the displayed claim as well.
            if old_year and old_year != entry["year"]:
                claim["text"] = re.sub(r"\b" + re.escape(old_year) + r"\b", entry["year"] or "year unverified", claim.get("text", ""))
            claim["evidence"].extend(e for e in entry["evidence"] if e not in claim["evidence"])
            retained.append(claim)
        result["claims"] = retained
        return result
