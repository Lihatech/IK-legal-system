"""Contract for evidence-backed material review findings."""
MATERIAL = {"contradiction", "unsupported_claim", "wrong_case", "fabricated_citation", "incorrect_disposition"}


def assess_review(verdict, findings, passages):
    if not isinstance(verdict, dict) or not isinstance(verdict.get("issues"), list):
        return ["Grounding reviewer returned an invalid issue schema"], []
    errors, warnings = [], list(verdict.get("warnings") or [])
    for issue in verdict["issues"]:
        if not isinstance(issue, dict):
            errors.append("Grounding reviewer returned an invalid issue")
            continue
        category = issue.get("category")
        reason = str(issue.get("reason", ""))
        if category not in MATERIAL:
            warnings.append(reason)
            continue
        agent, index = issue.get("agent"), issue.get("claim_index")
        claims = findings.get(agent, {}).get("claims", [])
        ids = issue.get("source_passage_ids", [])
        if not isinstance(index, int) or not 0 <= index < len(claims) or not ids or not all(key in passages for key in ids):
            errors.append("Grounding reviewer supplied a material objection without valid claim/source anchors; re-evaluate it")
            continue
        errors.append(f"{agent}: {category} in claim {index+1}: {reason} [source: {', '.join(ids)}]")
    return errors, warnings
