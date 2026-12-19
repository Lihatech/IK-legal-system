"""
agentic_ai/agents/legal_qa_agent.py
───────────────────────────────────
Specialized Agent: Legal Question Answering Agent
Matching Figure 1: Agentic AI Driven Judicial Assistance System.
Coordinates Module 3 (Port 8002), RAG, and Semantic Knowledge Base.
"""

import time
from typing import Dict, Any, List
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.models import AgentExecutionStep
from agentic_ai.tools.qa_tools import (
    query_legal_qa,
    get_qa_history,
    get_qa_stats,
    submit_answer_review
)


class LegalQAAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="legal_qa_agent",
            role_description="Executes RAG-based legal question answering, statutory cross-referencing, evidentiary analysis, and citation grounding."
        )

    def execute_task(self, task_instruction: str, context: Dict[str, Any] = None) -> AgentExecutionStep:
        t0 = time.time()
        context = context or {}
        step = AgentExecutionStep(
            agent_name=self.name,
            action_description=f"Answering legal query: {task_instruction[:80]}...",
            status="running"
        )

        tool_logs = []
        action_results = {}

        # 1. Query Legal QA RAG Backend (Port 8002)
        question = context.get("question") or task_instruction
        court = context.get("court", "all")
        language = context.get("language", "en")

        qa_res = query_legal_qa(question=question, court=court, language=language)
        tool_logs.append(self.log_tool_call("query_legal_qa", "Legal QA Backend (8002)", {"question": question, "court": court}, qa_res, qa_res.get("latency_ms", 0)))
        action_results["qa_response"] = qa_res.get("data")

        # 2. Check KB stats for confidence verification
        stats_res = get_qa_stats()
        tool_logs.append(self.log_tool_call("get_qa_stats", "Legal QA Backend (8002)", {}, stats_res, stats_res.get("latency_ms", 0)))
        action_results["kb_stats"] = stats_res.get("data")

        # 3. Context passing from other agents (e.g. Summary Agent or Case Processing Agent)
        prior_summary = context.get("summary") or ""
        case_analysis = context.get("case_analysis") or ""

        # 4. LLM synthesis with grounded citations
        system_prompt = (
            "You are the Legal Question Answering Agent in an Agentic AI Judicial Assistance System. "
            "Deliver an authoritative, grounded legal opinion citing specific case laws, statutes, and judicial precedents. "
            "Explicitly highlight: "
            "1. Definitive Legal Answer\n"
            "2. Statutory Foundations (e.g., IPC, CrPC, CPC, Constitution)\n"
            "3. Grounded Precedents & Citations\n"
            "4. Confidence & Evidentiary Standard\n"
            "5. Recommendation for Judicial Action"
        )
        user_prompt = (
            f"Legal Question: {question}\n"
            f"RAG Knowledge Base Answer: {str(action_results.get('qa_response'))[:2000]}\n"
            f"Prior Case/Summary Context: {str(prior_summary or case_analysis)[:1500]}\n"
            "Formulate the complete verified legal answer."
        )

        final_answer = self.call_llm(system_prompt, user_prompt)

        # Flag for human approval if confidence is low or sensitive ruling
        requires_approval = any(w in final_answer.lower() for w in ["uncertain", "judicial discretion", "conflicting precedents", "recommend judicial verification"])

        step.status = "requires_review" if requires_approval else "completed"
        step.requires_human_approval = requires_approval
        step.tool_calls = tool_logs
        step.output_summary = f"Synthesized legal answer with RAG citations."
        step.output_data = {
            "answer": final_answer,
            "qa_data": action_results.get("qa_response"),
            "requires_human_approval": requires_approval
        }
        step.latency_seconds = round(time.time() - t0, 2)
        return step

