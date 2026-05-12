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
    idempotency_key: str | None = None
    organization_id: str | None = None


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
    organization_id: str = "demo-org"
    workflow_type: WorkflowType
    status: WorkflowStatus
    title: str
    created_by: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    steps: list[AgentStep] = Field(default_factory=list)
    result: WorkflowResult | None = None
    error_message: str | None = None


class HumanDecision(BaseModel):
    decision: str
    reviewer: str
    notes: str = ""
    override_reason: str | None = None


class Metrics(BaseModel):
    workflow_volume: int
    automation_rate: float
    human_review_rate: float
    failure_rate: float
    p95_latency_seconds: float
    avg_latency_seconds: float
    citation_faithfulness: float
    tool_error_rate: float
    eval_score: float
    queue_backlog: int


class KnowledgeDocumentIn(BaseModel):
    source_id: str
    title: str
    body: str
    source_system: str = "manual"
    tags: list[str] = Field(default_factory=list)
    acl_roles: list[str] = Field(default_factory=list)


class KnowledgeDocumentOut(BaseModel):
    id: str
    organization_id: str
    source_id: str
    title: str
    body: str
    source_system: str
    tags: list[str]
    acl_roles: list[str]
    updated_at: datetime


class KnowledgeRetrieveRequest(BaseModel):
    query: str
    workflow_type: str = "ticket_triage"
    limit: int = 5


class ConnectorConfigIn(BaseModel):
    connector: str
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    secrets_ref: str | None = None


class ConnectorConfigOut(BaseModel):
    id: str
    organization_id: str
    connector: str
    enabled: bool
    config: dict[str, Any]
    secrets_ref: str | None
    updated_at: datetime
