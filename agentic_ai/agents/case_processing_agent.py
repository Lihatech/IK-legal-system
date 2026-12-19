"""
agentic_ai/agents/case_processing_agent.py
──────────────────────────────────────────
Specialized Agent: Case Processing Agent
Matching Figure 1: Agentic AI Driven Judicial Assistance System.
Coordinates Module 1 (Port 8000) and Module 2 (Port 8001).
Interfaces with Human Review & Approval.
"""

import time
from typing import Dict, Any, List
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.models import AgentExecutionStep, AgentMessage
from agentic_ai.tools.case_processing_tools import (
    get_all_cases,
    get_case_details,
    search_research_vectors,
    get_research_history,
    add_case_remark,
    search_google_legal
)


class CaseProcessingAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="case_processing_agent",
            role_description="Analyzes court judgments, extracts statutes, precedents, ratio decidendi, and coordinates with human review."
        )

    def execute_task(self, task_instruction: str, context: Dict[str, Any] = None) -> AgentExecutionStep:
        t0 = time.time()
        context = context or {}
        step = AgentExecutionStep(
            agent_name=self.name,
            action_description=f"Processing case: {task_instruction[:80]}...",
            status="running"
        )

        tool_logs = []
        action_results = {}

        # 1. Check if specific case file was requested or exists
        case_file = context.get("case_file")
        if case_file:
            detail_res = get_case_details(case_file)
            tool_logs.append(self.log_tool_call("get_case_details", "Main Backend (8000)", {"case_file": case_file}, detail_res, detail_res.get("latency_ms", 0)))
            action_results["case_details"] = detail_res.get("data")
        else:
            # Query existing case repository
            cases_res = get_all_cases()
            tool_logs.append(self.log_tool_call("get_all_cases", "Main Backend (8000)", {}, cases_res, cases_res.get("latency_ms", 0)))
            action_results["available_cases"] = cases_res.get("data")

        # 2. Semantic research search if search query exists in context or instruction
        query = context.get("query") or task_instruction
        if query:
            vec_res = search_research_vectors(query, top_k=3)
            tool_logs.append(self.log_tool_call("search_research_vectors", "Research Backend (8001)", {"query": query}, vec_res, vec_res.get("latency_ms", 0)))
            action_results["vector_matches"] = vec_res.get("data")

        # 3. LLM synthesis of case elements
        system_prompt = (
            "You are the Case Processing Agent in an Agentic AI Judicial Assistance System. "
            "Your role is to extract legal facts, relevant statutes, precedents, issues, and ratio decidendi. "
            "Highlight any sensitive findings that require Human Review and Approval by a Judge or Legal Officer."
        )
        user_prompt = (
            f"Instruction: {task_instruction}\n"
            f"Context Data from Modules: {str(action_results)[:2000]}\n"
            "Provide a structured legal case analysis with:\n"
            "1. Case Identification & Overview\n"
            "2. Statutory Provisions & Sections Invoked\n"
            "3. Key Legal Principles & Precedents\n"
            "4. Items Requiring Judicial Review/Approval (if any)"
        )

        analysis = self.call_llm(system_prompt, user_prompt)
        requires_approval = any(phrase in analysis.lower() for phrase in ["judicial review", "human approval", "require confirmation", "high stakes", "disposal"])

        step.status = "requires_review" if requires_approval else "completed"
        step.requires_human_approval = requires_approval
        step.tool_calls = tool_logs
        step.output_summary = f"Completed case analysis with {len(tool_logs)} module tool calls."
        step.output_data = {
            "analysis": analysis,
            "module_data": action_results,
            "requires_human_approval": requires_approval
        }
        step.latency_seconds = round(time.time() - t0, 2)
        return step

