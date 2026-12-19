"""
agentic_ai/agents/document_retrieval_agent.py
─────────────────────────────────────────────
Specialized Agent: Document Retrieval Agent
Matching Figure 1: Agentic AI Driven Judicial Assistance System.
Coordinates Module 5 (Port 8004) and automated Semantic Knowledge Base ingestion.
"""

import time
import hashlib
from pathlib import Path
from typing import Dict, Any, List
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.models import AgentExecutionStep
from agentic_ai.tools.retrieval_tools import (
    get_downloaded_judgments,
    download_kanoon_batch,
    read_judgment_text
)
from agentic_ai.tools.qa_tools import trigger_kb_indexing


class DocumentRetrievalAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="document_retrieval_agent",
            role_description="Searches Indian Kanoon, retrieves judgments, manages local court repositories, and streams files into the Semantic Knowledge Base."
        )

    def execute_task(self, task_instruction: str, context: Dict[str, Any] = None) -> AgentExecutionStep:
        t0 = time.time()
        context = context or {}
        step = AgentExecutionStep(
            agent_name=self.name,
            action_description=f"Retrieving legal documents: {task_instruction[:80]}...",
            status="running"
        )

        tool_logs = []
        action_results = {}

        # 1. First check existing local downloaded judgments
        existing_docs = get_downloaded_judgments()
        tool_logs.append(self.log_tool_call("get_downloaded_judgments", "Doc Retrieval (8004)", {}, existing_docs, existing_docs.get("latency_ms", 0)))
        action_results["local_files_found"] = existing_docs.get("count", 0)

        # 2. If user requested specific judgment download or search
        year = context.get("year")
        month = context.get("month")
        court = context.get("court", "Supreme Court of India")

        if year and month:
            download_res = download_kanoon_batch(year=year, month=month, court=court, max_count=context.get("max_count", 3))
            tool_logs.append(self.log_tool_call("download_kanoon_batch", "Doc Retrieval (8004)", {"year": year, "month": month, "court": court}, download_res, download_res.get("latency_ms", 0)))
            action_results["download_job"] = download_res.get("data")

        # 3. Read sample judgment if requested or match exists
        file_path = context.get("file_path")
        if not file_path and existing_docs.get("files"):
            # Use most relevant or first local document for downstream handoff
            file_path = existing_docs["files"][0]["full_path"]

        if file_path:
            text_res = read_judgment_text(file_path, max_chars=6000)
            tool_logs.append(self.log_tool_call("read_judgment_text", "Doc Repository (8004)", {"file_path": file_path}, text_res, text_res.get("latency_ms", 0)))
            action_results["extracted_text"] = text_res.get("content")
            action_results["target_file"] = file_path

            # Autonomous Knowledge Base Ingestion handoff (Decision 2 & 6 from Indian Kanoon MCP)
            if context.get("auto_index_kb", True) and text_res.get("success"):
                path_obj = Path(file_path)
                leading_id = path_obj.stem.split("_", 1)[0]
                if leading_id.isdigit():
                    stable_doc_id = leading_id
                else:
                    stable_doc_id = "local_" + hashlib.sha256(
                        str(path_obj.resolve()).lower().encode("utf-8")
                    ).hexdigest()[:20]
                index_res = trigger_kb_indexing(
                    file_path=file_path,
                    doc_id=stable_doc_id,
                    title=text_res.get("filename", "Judgment Document"),
                    court=court,
                    year=year or 2024,
                    month=month or "January"
                )
                tool_logs.append(self.log_tool_call("trigger_kb_indexing", "Legal QA KB (8002)", {"file_path": file_path}, index_res, index_res.get("latency_ms", 0)))
                action_results["kb_indexing"] = index_res.get("data")

        # 4. LLM synthesis of retrieval results
        system_prompt = (
            "You are the Document Retrieval Agent in an Agentic AI Judicial Assistance System. "
            "Report what legal judgments were located, their court origin, docket status, and availability for downstream analysis."
        )
        user_prompt = (
            f"Task: {task_instruction}\n"
            f"Retrieval Context: {str(action_results)[:2000]}\n"
            "Provide a concise retrieval brief summarizing available case documents and readiness for analysis."
        )

        brief = self.call_llm(system_prompt, user_prompt)

        step.status = "completed"
        step.tool_calls = tool_logs
        step.output_summary = f"Retrieved documents with {len(tool_logs)} operations. Files available for processing."
        step.output_data = {
            "retrieval_brief": brief,
            "target_file": action_results.get("target_file"),
            "extracted_text": action_results.get("extracted_text"),
            "module_data": action_results
        }
        step.latency_seconds = round(time.time() - t0, 2)
        return step

