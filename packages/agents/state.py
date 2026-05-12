"""Shared agent state used by LangGraph-style workflow graphs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from apps.api.app.schemas import AgentStep, Citation, ToolCall, WorkflowRequest, WorkflowResult


@dataclass
class AgentState:
    request: WorkflowRequest
    organization_id: str = "demo-org"
    role: str = "member"
    normalized: dict[str, Any] = field(default_factory=dict)
    citations: list[Citation] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    steps: list[AgentStep] = field(default_factory=list)
    result: WorkflowResult | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def add_step(self, name: str, summary: str, status: str = "completed") -> None:
        now = datetime.utcnow()
        self.steps.append(
            AgentStep(name=name, status=status, summary=summary, started_at=now, completed_at=now)
        )
