"""
agentic_ai/agents/judgment_summarization_agent.py
─────────────────────────────────────────────────
Specialized Agent: Judgment Summarization Agent
Matching Figure 1: Agentic AI Driven Judicial Assistance System.
Coordinates Module 4 (Port 8003) and Large Language Models.
"""

import time
from typing import Dict, Any, List
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.models import AgentExecutionStep
from agentic_ai.tools.summarization_tools import (
    get_summary_history,
    get_summary_details,
    summarize_pdf_document
)


class JudgmentSummarizationAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="judgment_summarization_agent",
            role_description="Synthesizes extensive court judgments into structured executive summaries, legal issue breakdowns, and statutory analyses."
        )

    def execute_task(self, task_instruction: str, context: Dict[str, Any] = None) -> AgentExecutionStep:
        t0 = time.time()
        context = context or {}
        step = AgentExecutionStep(
            agent_name=self.name,
            action_description=f"Summarizing judgment: {task_instruction[:80]}...",
            status="running"
        )

        tool_logs = []
        action_results = {}

        # 1. Check if a PDF file was passed (e.g. from Document Retrieval Agent)
        pdf_file = context.get("target_file") or context.get("pdf_file") or context.get("file_path")
        summary_length = context.get("summary_length", "medium")
        language = context.get("language", "english")
        detailed = context.get("detailed", True)

        if pdf_file and str(pdf_file).lower().endswith(".pdf"):
            summary_api_res = summarize_pdf_document(
                file_path=pdf_file,
                summary_length=summary_length,
                language=language,
                detailed=detailed
            )
            tool_logs.append(self.log_tool_call("summarize_pdf_document", "Summary Backend (8003)", {"pdf_file": pdf_file, "detailed": detailed}, summary_api_res, summary_api_res.get("latency_ms", 0)))
            action_results["summary_backend_data"] = summary_api_res.get("data")
        else:
            # Check summary history on Port 8003
            history_res = get_summary_history()
            tool_logs.append(self.log_tool_call("get_summary_history", "Summary Backend (8003)", {}, history_res, history_res.get("latency_ms", 0)))
            action_results["summary_history"] = history_res.get("data")

        # 2. Extract text passed from another agent (e.g. Document Retrieval Agent)
        extracted_text = context.get("extracted_text") or context.get("text")

        # 3. LLM synthesis of executive judgment summary
        system_prompt = (
            "You are the Judgment Summarization Agent in an Agentic AI Judicial Assistance System. "
            "Generate an authoritative, structured judicial summary. Include:\n"
            "• Executive Synopsis\n"
            "• Primary Issues & Questions of Law\n"
            "• Arguments of Petitioner / Appellant vs. Respondent\n"
            "• Ratio Decidendi (Core Legal Reasoning)\n"
            "• Final Disposition / Order"
        )
        user_prompt = (
            f"Instruction: {task_instruction}\n"
            f"Direct Text: {str(extracted_text)[:3000] if extracted_text else 'None provided'}\n"
            f"Backend Summary Data: {str(action_results)[:2000]}\n"
            "Produce the complete structured judicial summary."
        )

        summary_content = self.call_llm(system_prompt, user_prompt)

        step.status = "completed"
        step.tool_calls = tool_logs
        step.output_summary = f"Generated structured legal summary via Summary Module & LLM."
        step.output_data = {
            "summary": summary_content,
            "target_file": pdf_file,
            "module_data": action_results
        }
        step.latency_seconds = round(time.time() - t0, 2)
        return step

