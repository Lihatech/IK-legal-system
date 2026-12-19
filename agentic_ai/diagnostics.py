"""Observed verification failures and repair records; no generated explanations."""
import re

from agentic_ai.evidence import check_claims


def blocked_diagnostics(state):
    if state.get("status") != "blocked":
        return {}
    errors = [str(error) for error in state.get("errors", [])]
    source = state.get("source") or {}
    labels = source.get("page_labels", {})

    def excerpts(items):
        if not isinstance(items, list):
            return []
        return [{"passage_id": item.get("passage_id", ""), "page": item.get("page"),
                 "label": labels.get(str(item.get("page")), f"Source page {item.get('page', '?')}"),
                 "quote": item.get("quote", "")} for item in (items or []) if isinstance(item, dict)]

    claims, repairs, protocols = [], [], []
    for agent, finding in state.get("findings", {}).items():
        if not isinstance(finding, dict):
            continue
        protocols.extend({**record, "agent": agent} for record in finding.get("protocol_history", []))
        for index, claim in enumerate(finding.get("claims", [])):
            if not isinstance(claim, dict):
                continue
            identifier = f"{agent}:{index}"
            grade = state.get("claim_grades", {}).get(identifier) or {}
            anchored = [error for error in errors if re.search(r"(?<![\w:])" + re.escape(identifier) + r"(?!\d)", error)
                        or error.startswith(f"{agent}: claim {index+1} ")]
            try:
                local_errors = check_claims({"claims": [claim]}, state.get("pages", []), concluding=False)
            except (TypeError, ValueError, KeyError, AttributeError):
                local_errors = ["The verifier could not read the claim or its evidence data."]
            if not anchored and not local_errors and grade.get("label") not in ("contradicted", "insufficient"):
                continue
            claims.append({"id": identifier, "agent": agent, "number": index+1,
                           "text": str(claim.get("text", "")), "kind": claim.get("kind", ""),
                           "reported_grade": grade.get("label", "not_recorded"),
                           "check": "Source-reference protocol" if finding.get("protocol_failure") else grade.get("check", "Evidence verification"),
                           "reason": "Source references could not be corrected. No substantive evidence-support verdict was reached for this claim." if finding.get("protocol_failure") else str(grade.get("reason") or "No individual reason was recorded") if grade.get("label") in ("contradicted", "insufficient") else "\n".join(local_errors or anchored),
                           "evidence": excerpts(claim.get("evidence", []))})
        for record in finding.get("repair_history", []):
            repairs.append({**record, "agent": agent,
                            "candidate_evidence": excerpts(record.get("candidate_evidence", [])),
                            "repaired_evidence": excerpts((record.get("repaired_claim") or {}).get("evidence", []))})
    attempted = any(step.get("agent_name") == "claim_repair" for step in state.get("steps", []))
    if state.get("protocol_failed") or any(record.get("outcome") == "failed" for record in protocols):
        summary = "Source-reference correction failed. Evidence support remains undetermined; the recorded IDs and correction attempt are below."
    elif any("coverage incomplete" in error or "final disposition" in error for error in errors):
        summary = "The answer did not meet the required content or outcome checks."
    elif claims:
        summary = "One or more claims did not pass verification. The recorded reasons and source passages are below."
    elif not state.get("pages"):
        summary = "No readable, sufficient source was selected. See the recorded errors below."
    else:
        summary = "The run could not complete its processing or verification checks. See the recorded errors below."
    return {"summary": summary, "source": {"filename": source.get("filename", ""), "url": source.get("url", "")},
            "attempts_used": state.get("attempts", 0), "repair_attempted": attempted,
            "repair_status": "Repair was attempted, but unresolved checks still prevent review." if attempted else "No claim repair was recorded for this run.",
            "claims": claims, "repairs": repairs, "reference_protocols": protocols, "errors": errors}
