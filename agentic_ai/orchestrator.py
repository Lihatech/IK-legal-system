"""
agentic_ai/orchestrator.py
──────────────────────────
Master Orchestrator / Coordinator for the Agentic AI Judicial Assistance System.
Decomposes complex requests, schedules specialized agents, manages inter-agent
communication, and coordinates the Human Review & Approval loop.
"""

import time
import json
import uuid
import logging
import sys
from pathlib import Path

_CUR = Path(__file__).resolve().parent
_ROOT = _CUR.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_CUR) not in sys.path:
    sys.path.insert(0, str(_CUR))

from typing import Dict, Any, List, Optional
from openai import OpenAI
from agentic_ai.config import OPENAI_API_KEY, OPENAI_MODEL
from agentic_ai.models import (
    AgentExecutionStep,
    AgentMessage,
    AgentChatResponse,
    WorkflowRequest
)
from agentic_ai.agents.case_processing_agent import CaseProcessingAgent
from agentic_ai.agents.document_retrieval_agent import DocumentRetrievalAgent
from agentic_ai.agents.judgment_summarization_agent import JudgmentSummarizationAgent
from agentic_ai.agents.legal_qa_agent import LegalQAAgent

logger = logging.getLogger(__name__)


class AgenticOrchestrator:
    def __init__(self):
        self.client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
        self.model = OPENAI_MODEL

        # Register the 4 specialized agents matching Figure 1
        self.agents = {
            "case_processing_agent": CaseProcessingAgent(),
            "document_retrieval_agent": DocumentRetrievalAgent(),
            "judgment_summarization_agent": JudgmentSummarizationAgent(),
            "legal_qa_agent": LegalQAAgent()
        }

        # In-memory storage for active tasks, reviews, and histories
        self.tasks_store: Dict[str, Dict[str, Any]] = {}

    def plan_workflow(self, user_request: str, requested_modules: Optional[List[str]] = None) -> Dict[str, Any]:
        """Intelligently analyze request intent and formulate an execution plan."""
        # Check if modules were explicitly forced
        if requested_modules:
            agent_mapping = {
                "case_processing": "case_processing_agent",
                "core": "case_processing_agent",
                "research": "case_processing_agent",
                "retrieval": "document_retrieval_agent",
                "document_retrieval": "document_retrieval_agent",
                "summary": "judgment_summarization_agent",
                "summary_extractor": "judgment_summarization_agent",
                "qa": "legal_qa_agent",
                "legal_qa": "legal_qa_agent"
            }
            planned = [agent_mapping.get(m, m) for m in requested_modules if agent_mapping.get(m, m) in self.agents]
            if planned:
                return {
                    "intent": "User-specified multi-module workflow",
                    "plan": [{"agent": a, "task": f"Process user query: {user_request}"} for a in planned]
                }

        # Autonomous intent classification using LLM
        if self.client:
            prompt = (
                "You are the master coordinator in an Agentic AI Judicial Assistance System. "
                "Analyze the user's legal request and decide which specialized agents should be executed in order:\n"
                "- 'document_retrieval_agent': for finding, searching, or downloading judgments from Indian Kanoon or local repository.\n"
                "- 'case_processing_agent': for extracting legal facts, sections, statutes, case index lookups, or document analysis.\n"
                "- 'judgment_summarization_agent': for generating concise or detailed summaries, ratio decidendi, and legal briefs.\n"
                "- 'legal_qa_agent': for answering legal questions, evaluating statutory consequences, or legal RAG inquiries.\n\n"
                "Return a JSON object in this format:\n"
                "{\n"
                "  \"intent\": \"Brief description of intent\",\n"
                "  \"plan\": [\n"
                "    {\"agent\": \"agent_name\", \"task\": \"specific subtask description\"}\n"
                "  ]\n"
                "}"
            )
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": user_request}
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.1
                )
                parsed = json.loads(resp.choices[0].message.content)
                # Validate agents in plan
                valid_plan = [
                    item for item in parsed.get("plan", [])
                    if item.get("agent") in self.agents
                ]
                if valid_plan:
                    parsed["plan"] = valid_plan
                    return parsed
            except Exception as e:
                logger.warning(f"Orchestrator planning fallback triggered: {e}")

        # Deterministic Rule-Based Fallback
        req_lower = user_request.lower()
        plan = []

        if any(w in req_lower for w in ["find", "search", "retrieve", "download", "kanoon", "court records"]):
            plan.append({"agent": "document_retrieval_agent", "task": f"Retrieve relevant judgment documents for: {user_request}"})

        if any(w in req_lower for w in ["extract", "case", "parties", "statute", "section", "ipc", "crpc", "cpc", "analyze"]):
            plan.append({"agent": "case_processing_agent", "task": f"Analyze case facts and statutory provisions for: {user_request}"})

        if any(w in req_lower for w in ["summarize", "summary", "brief", "synopsis", "ratio"]):
            plan.append({"agent": "judgment_summarization_agent", "task": f"Generate structured legal summary for: {user_request}"})

        if any(w in req_lower for w in ["what", "how", "why", "is", "can", "whether", "question", "answer", "bail", "conviction"]) or not plan:
            plan.append({"agent": "legal_qa_agent", "task": f"Answer legal query with statutory references: {user_request}"})

        return {
            "intent": "Autonomous multi-module legal assistance",
            "plan": plan
        }

    def execute_workflow(
        self,
        user_request: str,
        conversation_id: Optional[str] = None,
        context_data: Optional[Dict[str, Any]] = None,
        requested_modules: Optional[List[str]] = None
    ) -> AgentChatResponse:
        """Coordinate and execute the complete agentic workflow across modules."""
        t0 = time.time()
        conv_id = conversation_id or str(uuid.uuid4())[:8]
        task_id = f"task_{int(time.time())}_{str(uuid.uuid4())[:6]}"

        planning_result = self.plan_workflow(user_request, requested_modules)
        intent = planning_result.get("intent", "General Legal Inquiry")
        plan = planning_result.get("plan", [])

        execution_steps: List[AgentExecutionStep] = []
        agent_messages: List[AgentMessage] = []
        shared_context = dict(context_data or {})
        pending_approvals = []

        # Initial coordinator message
        agent_messages.append(AgentMessage(
            sender="orchestrator",
            recipient="all",
            message_type="workflow_started",
            payload={"intent": intent, "steps_count": len(plan)},
            summary=f"Orchestrator planned {len(plan)} agent steps: {[p['agent'] for p in plan]}"
        ))

        previous_agent = "orchestrator"

        # Execute each planned agent in sequence with inter-agent message passing
        for idx, step_info in enumerate(plan):
            agent_name = step_info["agent"]
            task_desc = step_info["task"]
            agent_instance = self.agents.get(agent_name)

            if not agent_instance:
                continue

            # Pass message from previous agent to current agent
            if previous_agent != agent_name:
                handoff_msg = AgentMessage(
                    sender=previous_agent,
                    recipient=agent_name,
                    message_type="task_handoff",
                    payload={"step_index": idx, "shared_keys": list(shared_context.keys())},
                    summary=f"{previous_agent} passed context data to {agent_name}"
                )
                agent_messages.append(handoff_msg)

            # Execute agent task
            try:
                step_result = agent_instance.execute_task(task_desc, context=shared_context)
                execution_steps.append(step_result)

                # Merge agent output into shared context for downstream agents
                if step_result.output_data:
                    for k, v in step_result.output_data.items():
                        if v:
                            shared_context[k] = v

                # Agent result passing message
                result_msg = AgentMessage(
                    sender=agent_name,
                    recipient="orchestrator",
                    message_type="result_pass",
                    payload={"step_id": step_result.step_id, "status": step_result.status},
                    summary=f"{agent_name} completed task ({step_result.status})"
                )
                agent_messages.append(result_msg)

                # Check if this step flagged Human Review & Approval
                if step_result.requires_human_approval:
                    pending_approvals.append({
                        "task_id": task_id,
                        "step_id": step_result.step_id,
                        "agent": agent_name,
                        "description": step_result.action_description,
                        "summary": step_result.output_summary,
                        "data": step_result.output_data
                    })

                previous_agent = agent_name

            except Exception as e:
                logger.error(f"Error executing {agent_name}: {e}", exc_info=True)
                err_step = AgentExecutionStep(
                    agent_name=agent_name,
                    action_description=task_desc,
                    status="failed",
                    output_summary=f"Error executing agent: {str(e)}"
                )
                execution_steps.append(err_step)

        # Final Synthesis by Orchestrator
        final_response = self._synthesize_final_response(user_request, intent, execution_steps)

        response = AgentChatResponse(
            conversation_id=conv_id,
            task_id=task_id,
            user_intent=intent,
            planned_agents=[p["agent"] for p in plan],
            execution_steps=execution_steps,
            agent_messages=agent_messages,
            final_response=final_response,
            requires_approval=len(pending_approvals) > 0,
            pending_approvals=pending_approvals,
            latency_seconds=round(time.time() - t0, 2)
        )

        # Store task state
        self.tasks_store[task_id] = response.model_dump()
        return response

    def _synthesize_final_response(self, user_request: str, intent: str, steps: List[AgentExecutionStep]) -> str:
        """Synthesize a unified judicial response combining all agent findings."""
        if not steps:
            return "No agents were activated for this request. Please clarify your legal query."

        # Compile summaries
        agent_findings = []
        for s in steps:
            data = s.output_data
            text = (
                data.get("answer") or
                data.get("summary") or
                data.get("analysis") or
                data.get("retrieval_brief") or
                s.output_summary
            )
            agent_findings.append(f"### {s.agent_name.replace('_', ' ').title()}\n{text}")

        combined_findings = "\n\n".join(agent_findings)

        if self.client:
            sys_prompt = (
                "You are the Lead Judicial AI Assistant in an Agentic AI Judicial Assistance System. "
                "Synthesize the findings of your specialized agents (Case Processing, Retrieval, Summarization, Legal QA) "
                "into a comprehensive, judge-ready report with clear headers, legal reasoning, citations, and actionable conclusions."
            )
            user_prompt = (
                f"Original User Request: {user_request}\n"
                f"Detected Intent: {intent}\n\n"
                f"Agent Outputs:\n{combined_findings[:5000]}\n\n"
                "Provide an authoritative, clear, and comprehensive judicial brief."
            )
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.2
                )
                return resp.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"Synthesis LLM call failed: {e}")

        # Fallback to structured compilation
        return (
            f"## Judicial Assistance Report\n\n"
            f"**Intent**: {intent}\n\n"
            f"{combined_findings}"
        )

    def process_human_review(self, task_id: str, action: str, feedback: str = "", modified_data: Optional[Dict] = None) -> Dict[str, Any]:
        """Record Human Review & Approval decision by a judge/lawyer."""
        task = self.tasks_store.get(task_id)
        if not task:
            return {"success": False, "error": f"Task {task_id} not found"}

        task["approval_record"] = {
            "decision": action,  # approve, reject, modify
            "reviewed_by": "Legal User / Judge",
            "feedback": feedback,
            "modified_data": modified_data,
            "timestamp": time.time()
        }
        task["requires_approval"] = False
        self.tasks_store[task_id] = task

        return {
            "success": True,
            "task_id": task_id,
            "decision": action,
            "message": f"Human review decision '{action}' recorded successfully."
        }


# Singleton orchestrator instance
orchestrator = AgenticOrchestrator()
