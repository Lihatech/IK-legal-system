"""
agentic_ai/models.py
───────────────────
Data models and schemas for the Agentic AI Judicial Assistance System.
"""

from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field
from datetime import datetime
import uuid


class ToolCallLog(BaseModel):
    tool_name: str
    target_module: str
    input_params: Dict[str, Any] = Field(default_factory=dict)
    output: Any = None
    status: str = "success"  # success, error, skipped
    latency_ms: float = 0.0
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class AgentMessage(BaseModel):
    sender: str  # e.g., "orchestrator", "document_retrieval_agent", "case_processing_agent"
    recipient: str  # e.g., "case_processing_agent", "legal_qa_agent", "all"
    message_type: str = "task_handoff"  # task_handoff, result_pass, query, status_update
    payload: Dict[str, Any] = Field(default_factory=dict)
    summary: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class AgentExecutionStep(BaseModel):
    step_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    agent_name: str
    action_description: str
    status: str = "pending"  # pending, running, completed, requires_review, rejected, failed
    tool_calls: List[ToolCallLog] = Field(default_factory=list)
    output_summary: str = ""
    output_data: Dict[str, Any] = Field(default_factory=dict)
    requires_human_approval: bool = False
    approval_status: Optional[str] = None  # approved, rejected, modified, None
    approval_notes: Optional[str] = None
    latency_seconds: float = 0.0


class HumanReviewRequest(BaseModel):
    task_id: str
    step_id: Optional[str] = None
    action: str  # "approve", "reject", "modify"
    feedback: str = ""
    modified_data: Optional[Dict[str, Any]] = None


class AgentChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    auto_execute: bool = True
    active_case_file: Optional[str] = None
    context_data: Optional[Dict[str, Any]] = None
    requested_modules: Optional[List[Literal["case_processing_agent", "reference_agent", "judgment_summarization_agent", "legal_qa_agent"]]] = None
    force_rerun: bool = False


class AgentChatResponse(BaseModel):
    workflow_status: str = "running"
    conversation_id: str
    task_id: str
    user_intent: str
    planned_agents: List[str]
    execution_steps: List[AgentExecutionStep]
    agent_messages: List[AgentMessage]
    final_response: str
    request: str = ""
    report_kind: str = "legal_answer"
    evidence_sources: Dict[str, Any] = Field(default_factory=dict)
    diagnostics: Dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    pending_approvals: List[Dict[str, Any]] = Field(default_factory=list)
    latency_seconds: float = 0.0
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class WorkflowRequest(BaseModel):
    workflow_type: str  # "case_intake", "judgment_qa", "precedent_search", "statutory_compliance"
    input_text: Optional[str] = None
    file_path: Optional[str] = None
    court: Optional[str] = "Supreme Court of India"
    year: Optional[int] = None
    month: Optional[str] = None
    query: Optional[str] = None
    preferences: Optional[Dict[str, Any]] = None


class SystemStatusResponse(BaseModel):
    agentic_system: str = "online"
    agents: List[Dict[str, Any]]
    modules: Dict[str, Dict[str, Any]]
    llm_connected: bool
    model_name: str

