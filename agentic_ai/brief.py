"""Render verified claims once; do not introduce new LLM prose after grading."""
import re
from agentic_ai.evidence import normalize


GROUPS = [
    ("Decision and relief", {"final_order", "remand"}),
    ("Material facts", {"fact"}),
    ("Issues", {"issue"}),
    ("Legal reasoning and principles", {"ratio", "principle"}),
    ("Answer", {"answer"}),
    ("Statutes and precedents", {"statute", "precedent"}),
]


def display_kind(claim):
    kind = claim.get("kind")
    text = claim.get("text", "").lower()
    # A model may label a principle as a statutory reference. Classify the
    # display by its content without rewriting the verified claim itself.
    if kind in ("statute", "precedent") and re.search(r"\b(principle|doctrine)\b", text) and not re.search(r"\b(section|rule|article|act|code)\s+\d", text):
        return "principle"
    return kind


def repeated_principle(claim, previous):
    if display_kind(claim) not in ("principle", "ratio"):
        return False
    words = normalize(claim.get("text", ""))
    themes = ("audi alteram partem", "nemo judex", "doctrine of necessity")
    for theme in themes:
        if theme not in words:
            continue
        for older in previous:
            if display_kind(older) not in ("principle", "ratio") or theme not in normalize(older.get("text", "")):
                continue
            # Keep distinct applications/qualifications even if they invoke the
            # same maxim. Only collapse repeated general definitions.
            specifics = r"\b(original|appellate|revisional|cancell?ation|except|unless|however|prejudice|recusal|collector|commissioner)\b"
            if not re.search(specifics, words) and not re.search(specifics, normalize(older.get("text", ""))):
                return True
    return False


def build_brief(state):
    source = state["source"]
    parts = ["Judicial brief — draft for human review", source["filename"]]
    evidence, used, counter = {}, set(), 0
    emitted_claims = []
    source_notes = []
    # Prefer direct analysis; other specialists fill genuine gaps.
    records = [claim for agent in ("case_processing_agent", "legal_qa_agent", "reference_agent", "judgment_summarization_agent") for claim in state["findings"].get(agent, {}).get("claims", [])]
    for title, kinds in GROUPS:
        section = []
        count = 0
        emitted_kinds = set()
        for claim in records:
            if display_kind(claim) not in kinds:
                continue
            if repeated_principle(claim, emitted_claims):
                continue
            if claim.get("kind") in ("final_order", "remand") and claim["kind"] in emitted_kinds:
                continue
            key = normalize(claim.get("text", ""))
            words = set(key.split())
            if key in used or any(len(words & set(old.split())) / max(1, len(words | set(old.split()))) > .72 for old in used):
                continue
            if count >= (8 if "precedent" in kinds else 2 if kinds == {"fact"} else 4):
                continue
            used.add(key)
            counter += 1
            ref = f"S{counter}"
            evidence[ref] = {"claim": claim["text"], "excerpts": claim["evidence"]}
            text = claim["text"]
            if claim.get("kind") == "statute" and re.search(r"\bSection\s+3\b.*Panchayat.*\bRules,?\s*1995", text, re.I):
                text += ' (wording reproduced from the judgment; the source calls this “Section 3” of the Rules)'
                source_notes.append('The “Section 3” reference is reproduced as written in the source judgment, rather than silently corrected. Check the underlying Rules for formal provision numbering.')
            if claim.get("kind") == "precedent" and claim.get("verified_citation") and claim["verified_citation"] not in text:
                text += " — " + claim["verified_citation"]
            section.append(f"• {text} [{ref}]")
            emitted_claims.append(claim)
            emitted_kinds.add(claim["kind"])
            count += 1
        if section:
            parts.extend(["\n" + title, "\n".join(section)])
    limitations = list(dict.fromkeys(f"{agent.replace('_', ' ').title()}: {note}" for agent, result in state["findings"].items() for note in result.get("limitations", [])))
    if limitations:
        parts.extend(["\nLimitations", "\n".join(limitations)])
    if source_notes:
        parts.extend(["\nSource wording notes", "\n".join(dict.fromkeys(source_notes))])
    return "\n\n".join(parts), evidence
