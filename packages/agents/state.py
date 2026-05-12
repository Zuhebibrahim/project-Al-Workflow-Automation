from dataclasses import dataclass, field
from typing import Any

from apps.api.app.schemas import AgentStep, Citation, ToolCall, WorkflowRequest, WorkflowResult


@dataclass
class AgentState:
    request: WorkflowRequest
    normalized: dict[str, Any] = field(default_factory=dict)
    citations: list[Citation] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    steps: list[AgentStep] = field(default_factory=list)
    result: WorkflowResult | None = None

    def add_step(self, name: str, summary: str, status: str = "completed") -> None:
        self.steps.append(AgentStep(name=name, status=status, summary=summary))
