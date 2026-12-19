"""Controlled manual regression using the configured app model; never prints keys."""
from pathlib import Path
import json
import sys
import uuid
from agentic_ai.graph_workflow import orchestrator
from agentic_ai.evidence import expand_order_evidence, source_passages
from agentic_ai.config import PROJECT_ROOT


def main():
    output = PROJECT_ROOT / "agentic_ai" / "runtime" / "live_regression.json"
    if "--recheck-saved" in sys.argv:
        previous = json.loads(output.read_text(encoding="utf-8"))
        state = dict(orchestrator.graph.get_state({"configurable": {"thread_id": previous["task_id"]}}).values)
        for findings in state["findings"].values():
            expand_order_evidence(findings, source_passages(state["pages"]))
        task_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": task_id}}
        state.update(status="running", errors=[], attempts=2)
        orchestrator.graph.update_state(config, state, as_node="extract_facts")
        result = orchestrator.response(task_id, orchestrator.graph.invoke(None, config))
        output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        print("Status:", result.workflow_status, flush=True)
        print(result.final_response, flush=True)
        return
    matches = list((PROJECT_ROOT / "indiankanoon-mcp" / "downloads").rglob("82502670_*.pdf"))
    if len(matches) != 1:
        raise RuntimeError("Expected the single local Krishnadatt regression PDF")
    result = orchestrator.execute_workflow(
        "Analyze this judgment. Identify material facts, issues, the actual final decision, cited precedents and legal principles. Explain why the Supreme Court refused to remand. Provide a concise English summary with direct evidence.",
        context_data={"file_path": str(matches[0])})
    output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print("Status:", result.workflow_status, flush=True)
    print(result.final_response, flush=True)
    print("Saved local result:", output, flush=True)


if __name__ == "__main__":
    main()
