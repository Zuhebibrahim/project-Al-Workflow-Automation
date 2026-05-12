from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class WorkflowType(StrEnum):
    ticket_triage = "ticket_triage"
    document_analysis = "document_analysis"
    reporting = "reporting"
    approval = "approval"


class WorkflowStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_for_human = "waiting_for_human"
    completed = "completed"
    failed = "failed"


class Citation(BaseModel):
    source_id: str
    title: str
    excerpt: str
    score: float
    stale: bool = False


class ToolCall(BaseModel):
    tool_name: str
    request_id: str
    status: str
    arguments: dict[str, Any]
    response_summary: str


class AgentStep(BaseModel):
    name: str
    status: str
    summary: str
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: datetime | None = None


class WorkflowRequest(BaseModel):
    workflow_type: WorkflowType
    title: str
    description: str
    source_system: str = "demo"
    priority: str = "medium"
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowResult(BaseModel):
    recommendation: str
    summary: str
    confidence: float
    requires_human_review: bool
    citations: list[Citation] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    structured_output: dict[str, Any] = Field(default_factory=dict)


class WorkflowRun(BaseModel):
    id: str
    organization_id: str = "northstar-claims"
    workflow_type: WorkflowType
    status: WorkflowStatus
    title: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    steps: list[AgentStep] = Field(default_factory=list)
    result: WorkflowResult | None = None


class HumanDecision(BaseModel):
    decision: str
    reviewer: str
    notes: str = ""
    override_reason: str | None = None
