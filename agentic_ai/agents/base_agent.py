"""
agentic_ai/agents/base_agent.py
───────────────────────────────
Base Agent class providing common LLM integration, tool execution logging,
and inter-agent message passing capabilities.
"""

import time
import logging
from typing import Dict, Any, List, Optional
from openai import OpenAI
from agentic_ai.config import OPENAI_API_KEY, OPENAI_MODEL
from agentic_ai.models import ToolCallLog, AgentMessage, AgentExecutionStep

logger = logging.getLogger(__name__)


class BaseAgent:
    def __init__(self, name: str, role_description: str):
        self.name = name
        self.role_description = role_description
        self.client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
        self.model = OPENAI_MODEL

    def log_tool_call(self, tool_name: str, target_module: str, params: Dict[str, Any], result: Any, latency_ms: float) -> ToolCallLog:
        return ToolCallLog(
            tool_name=tool_name,
            target_module=target_module,
            input_params=params,
            output=result,
            status="success" if result.get("success", True) else "error",
            latency_ms=round(latency_ms, 2)
        )

    def create_message(self, recipient: str, message_type: str, payload: Dict[str, Any], summary: str = "") -> AgentMessage:
        return AgentMessage(
            sender=self.name,
            recipient=recipient,
            message_type=message_type,
            payload=payload,
            summary=summary or f"{self.name} dispatched {message_type} to {recipient}"
        )

    def call_llm(self, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        """Execute an LLM completion for reasoning and synthesis."""
        if not self.client:
            return f"[{self.name}] LLM unavailable: OPENAI_API_KEY not configured. Using deterministic rule fallback."

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"LLM call failed in {self.name}: {e}")
            return f"[{self.name}] Error invoking LLM ({self.model}): {str(e)}"

