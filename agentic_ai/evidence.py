"""Pure source checks shared by the graph and offline regression tests."""
import re
import unicodedata

CLAIM_KINDS = {"fact", "issue", "argument", "ratio", "final_order", "remand", "precedent", "statute", "principle", "summary", "answer"}


def normalize(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value))).strip().casefold()


def source_passages(pages):
    """Immutable excerpts: the model chooses IDs, never writes source quotes."""
    passages = {}
    for page_number, text in enumerate(pages, 1):
        # Contiguous excerpts preserve exact PDF extraction, including line breaks.
        for index, match in enumerate(re.finditer(r"[\s\S]{1,800}(?:\s|$)", text), 1):
            passages[f"p{page_number}s{index}"] = {"page": page_number, "quote": match.group()}
    return passages


def bind_evidence(result, passages):
    for claim in result.get("claims", []):
        bound = []
        for item in claim.get("evidence", []):
            passage = passages.get(item.get("passage_id"))
            if passage:
                bound.append({**passage, "passage_id": item["passage_id"]})
            else:
                # Unknown references fail validation rather than disappearing.
                bound.append({"page": 0, "quote": ""})
        claim["evidence"] = bound
    return expand_order_evidence(result, passages)


def expand_order_evidence(result, passages):
    """Keep the disposition/remand sentence's continuation across reflowed pages."""
    keys = list(passages)
    for claim in result.get("claims", []):
        if claim.get("kind") not in ("final_order", "remand") and "remand" not in claim.get("text", "").lower():
            continue
        evidence = claim.get("evidence", [])
        included = {e.get("passage_id") for e in evidence}
        for item in list(evidence):
            if item.get("passage_id") not in passages:
                continue
            pos = keys.index(item["passage_id"])
            for key in keys[max(0,pos-1):pos+3]:
                if key not in included:
                    evidence.append({"passage_id": key, **passages[key]})
                    included.add(key)
    return result


def citation_text(value):
    value = re.sub(r"\b\d+\s+of\s+\d+\b", " ", normalize(value))
    value = re.sub(r"\bcommr(?=\b|\d)\.?", "commissioner", value)
    value = re.sub(r"\b(?:versus|vs|v)\.?\b", "v", value)
    return re.sub(r"[^a-z0-9]", "", value)


def citation_name_pattern(name):
    """Exact normalized names with a controlled reporter-abbreviation alias."""
    key = citation_text(name)
    pattern = r"[\W_]*".join(map(re.escape, key))
    full = r"[\W_]*".join("commissioner")
    short = r"[\W_]*".join("commr")
    return re.compile(pattern.replace(full, f"(?:{full}|{short})"), re.IGNORECASE)


def check_claims(result, pages, concluding=False):
    errors = []
    claims = result.get("claims", [])
    if not claims:
        return ["No supported claims returned"]
    for claim in claims:
        if claim.get("kind") not in CLAIM_KINDS:
            errors.append(f"Invalid claim kind: {claim.get('kind')}; use a defined legal claim type")
        evidence = claim.get("evidence", [])
        if not evidence:
            errors.append("Claim has no page evidence")
        for item in evidence:
            page = item.get("page")
            quote = normalize(item.get("quote", ""))
            if not isinstance(page, int) or not 1 <= page <= len(pages):
                errors.append("Invalid evidence page")
            elif len(quote) < 20 or quote not in normalize(pages[page - 1]):
                errors.append("Evidence quote does not occur on source page")
        if claim.get("kind") in ("final_order", "remand"):
            if not any(isinstance(e.get("page"), int) and e["page"] > len(pages) * .65 for e in evidence):
                errors.append("Final order/remand lacks concluding-page evidence")
        if claim.get("kind") == "precedent":
            source = " ".join(pages[e["page"] - 1] for e in evidence
                              if isinstance(e.get("page"), int) and 1 <= e["page"] <= len(pages))
            if not claim.get("name") or citation_text(claim["name"]) not in citation_text(source):
                candidates = [key for key, passage in source_passages(pages).items()
                              if claim.get("name") and citation_text(claim["name"]) in citation_text(passage["quote"])]
                errors.append(f"Precedent name is absent from cited page: {claim.get('name')}. Select its actual source passages: {candidates[:6]}")
            year = str(claim.get("year") or "")
            # A historical date on the same page is not a citation year.
            citation_pattern = rf"(?:\b{re.escape(year)}[\])]?\s*(?:\(\d+\)|\d+)?\s*(?:SCC|AIR|INSC|SCR|AC|All\s+ER|WLR|MP\s+WN)|\bAIR\s+{re.escape(year)}\b)"
            if year and not re.search(citation_pattern, source, flags=re.IGNORECASE):
                errors.append(f"Precedent year is absent from cited page citation: {claim.get('name')} ({year}). Select the citation footnote passage or leave year empty; do not use an event date.")
    if concluding and not any(c.get("kind") == "final_order" for c in claims):
        errors.append("Actual final disposition is missing")
    return errors
