"""Repository interfaces and SQLAlchemy implementations for workflow persistence."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.db.models import (
    AgentStepModel,
    AuditEvent,
    CitationModel,
    HumanDecisionModel,
    JobRecord,
    ToolCallModel,
    WorkflowRunModel,
)
from apps.api.app.schemas import (
    AgentStep,
    Citation,
    HumanDecision,
    ToolCall,
    WorkflowRequest,
    WorkflowResult,
    WorkflowRun,
    WorkflowStatus,
    WorkflowType,
)


class WorkflowRepository(Protocol):
    def create(
        self,
        run: WorkflowRun,
        request: WorkflowRequest,
        idempotency_key: str | None = None,
    ) -> WorkflowRun: ...

    def get(self, organization_id: str, run_id: str) -> WorkflowRun | None: ...

    def list(self, organization_id: str, limit: int = 100) -> list[WorkflowRun]: ...

    def update(self, run: WorkflowRun) -> WorkflowRun: ...

    def append_step(self, organization_id: str, run_id: str, step: AgentStep) -> None: ...

    def append_decision(self, organization_id: str, run_id: str, decision: HumanDecision) -> None: ...

    def find_by_idempotency_key(self, organization_id: str, key: str) -> WorkflowRun | None: ...


class AuditWriter(Protocol):
    def write(
        self,
        organization_id: str,
        actor: str,
        action: str,
        target_id: str | None = None,
        target_type: str | None = None,
        metadata: dict | None = None,
    ) -> None: ...


# ---------------------------------------------------------------------------
# SQLAlchemy-backed repository
# ---------------------------------------------------------------------------


class SqlWorkflowRepository:
    """Postgres/SQLite-backed repository using SQLAlchemy."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        run: WorkflowRun,
        request: WorkflowRequest,
        idempotency_key: str | None = None,
    ) -> WorkflowRun:
        model = WorkflowRunModel(
            id=run.id,
            organization_id=run.organization_id,
            workflow_type=run.workflow_type.value,
            status=run.status.value,
            title=run.title,
            description=request.description,
            source_system=request.source_system,
            priority=request.priority,
            payload=request.payload,
            idempotency_key=idempotency_key,
            created_by=run.created_by,
            created_at=run.created_at,
            updated_at=run.updated_at,
            requires_human_review=run.result.requires_human_review if run.result else False,
            structured_output=run.result.structured_output if run.result else {},
        )
        self.session.add(model)
        self.session.flush()
        return self._to_schema(model)

    def get(self, organization_id: str, run_id: str) -> WorkflowRun | None:
        model = self.session.get(WorkflowRunModel, run_id)
        if not model or model.organization_id != organization_id:
            return None
        return self._to_schema(model)

    def list(self, organization_id: str, limit: int = 100) -> list[WorkflowRun]:
        stmt = (
            select(WorkflowRunModel)
            .where(WorkflowRunModel.organization_id == organization_id)
            .order_by(WorkflowRunModel.created_at.desc())
            .limit(limit)
        )
        return [self._to_schema(row) for row in self.session.scalars(stmt).all()]

    def update(self, run: WorkflowRun) -> WorkflowRun:
        model = self.session.get(WorkflowRunModel, run.id)
        if not model or model.organization_id != run.organization_id:
            raise LookupError(f"Workflow run {run.id} not found for org {run.organization_id}")

        model.status = run.status.value
        model.title = run.title
        model.updated_at = run.updated_at
        if run.result:
            model.recommendation = run.result.recommendation
            model.summary = run.result.summary
            model.confidence = run.result.confidence
            model.requires_human_review = run.result.requires_human_review
            model.structured_output = run.result.structured_output
            self._sync_citations(model, run.result.citations)
            self._sync_tool_calls(model, run.result.tool_calls)
        self._sync_steps(model, run.steps)
        self.session.flush()
        return self._to_schema(model)

    def append_step(self, organization_id: str, run_id: str, step: AgentStep) -> None:
        model = self.session.get(WorkflowRunModel, run_id)
        if not model or model.organization_id != organization_id:
            raise LookupError(f"Workflow run {run_id} not found")
        position = len(model.steps)
        duration_ms: int | None = None
        if step.completed_at and step.started_at:
            duration_ms = int((step.completed_at - step.started_at).total_seconds() * 1000)
        model.steps.append(
            AgentStepModel(
                run_id=run_id,
                position=position,
                name=step.name,
                status=step.status,
                summary=step.summary,
                started_at=step.started_at,
                completed_at=step.completed_at,
                duration_ms=duration_ms,
            )
        )
        model.updated_at = datetime.utcnow()
        self.session.flush()

    def append_decision(self, organization_id: str, run_id: str, decision: HumanDecision) -> None:
        model = self.session.get(WorkflowRunModel, run_id)
        if not model or model.organization_id != organization_id:
            raise LookupError(f"Workflow run {run_id} not found")
        model.decisions.append(
            HumanDecisionModel(
                run_id=run_id,
                decision=decision.decision,
                reviewer=decision.reviewer,
                notes=decision.notes,
                override_reason=decision.override_reason,
            )
        )
        self.session.flush()

    def find_by_idempotency_key(self, organization_id: str, key: str) -> WorkflowRun | None:
        stmt = select(WorkflowRunModel).where(
            WorkflowRunModel.organization_id == organization_id,
            WorkflowRunModel.idempotency_key == key,
        )
        model = self.session.scalars(stmt).first()
        return self._to_schema(model) if model else None

    # ---------------- helpers ----------------

    def _sync_steps(self, model: WorkflowRunModel, steps: list[AgentStep]) -> None:
        existing = {(step.position, step.name) for step in model.steps}
        for index, step in enumerate(steps):
            key = (index, step.name)
            if key in existing:
                continue
            duration_ms: int | None = None
            if step.completed_at and step.started_at:
                duration_ms = int((step.completed_at - step.started_at).total_seconds() * 1000)
            model.steps.append(
                AgentStepModel(
                    run_id=model.id,
                    position=index,
                    name=step.name,
                    status=step.status,
                    summary=step.summary,
                    started_at=step.started_at,
                    completed_at=step.completed_at,
                    duration_ms=duration_ms,
                )
            )

    def _sync_citations(self, model: WorkflowRunModel, citations: list[Citation]) -> None:
        model.citations.clear()
        for citation in citations:
            model.citations.append(
                CitationModel(
                    run_id=model.id,
                    source_id=citation.source_id,
                    title=citation.title,
                    excerpt=citation.excerpt,
                    score=citation.score,
                    stale=citation.stale,
                )
            )

    def _sync_tool_calls(self, model: WorkflowRunModel, tool_calls: list[ToolCall]) -> None:
        model.tool_calls.clear()
        for call in tool_calls:
            model.tool_calls.append(
                ToolCallModel(
                    run_id=model.id,
                    tool_name=call.tool_name,
                    request_id=call.request_id,
                    status=call.status,
                    arguments=call.arguments,
                    response_summary=call.response_summary,
                    attempts=0,
                )
            )

    def _to_schema(self, model: WorkflowRunModel) -> WorkflowRun:
        result: WorkflowResult | None = None
        if model.recommendation is not None or model.summary is not None:
            result = WorkflowResult(
                recommendation=model.recommendation or "",
                summary=model.summary or "",
                confidence=model.confidence or 0.0,
                requires_human_review=model.requires_human_review,
                citations=[
                    Citation(
                        source_id=c.source_id,
                        title=c.title,
                        excerpt=c.excerpt,
                        score=c.score,
                        stale=c.stale,
                    )
                    for c in model.citations
                ],
                tool_calls=[
                    ToolCall(
                        tool_name=t.tool_name,
                        request_id=t.request_id,
                        status=t.status,
                        arguments=t.arguments,
                        response_summary=t.response_summary,
                    )
                    for t in model.tool_calls
                ],
                structured_output=model.structured_output or {},
            )

        return WorkflowRun(
            id=model.id,
            organization_id=model.organization_id,
            workflow_type=WorkflowType(model.workflow_type),
            status=WorkflowStatus(model.status),
            title=model.title,
            created_by=model.created_by,
            created_at=model.created_at,
            updated_at=model.updated_at,
            steps=[
                AgentStep(
                    name=s.name,
                    status=s.status,
                    summary=s.summary,
                    started_at=s.started_at,
                    completed_at=s.completed_at,
                )
                for s in model.steps
            ],
            result=result,
            error_message=model.error_message,
        )


class SqlAuditWriter:
    def __init__(self, session: Session) -> None:
        self.session = session

    def write(
        self,
        organization_id: str,
        actor: str,
        action: str,
        target_id: str | None = None,
        target_type: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        self.session.add(
            AuditEvent(
                organization_id=organization_id,
                actor=actor,
                action=action,
                target_type=target_type,
                target_id=target_id,
                metadata_json=metadata or {},
            )
        )


# ---------------------------------------------------------------------------
# In-memory implementation (used for fast tests and the legacy demo path)
# ---------------------------------------------------------------------------


class InMemoryWorkflowRepository:
    """In-memory repository mirroring the SQL contract for tests and local demos."""

    def __init__(self) -> None:
        self._runs: dict[str, OrderedDict[str, WorkflowRun]] = {}
        self._idempotency: dict[str, dict[str, str]] = {}

    def create(
        self,
        run: WorkflowRun,
        request: WorkflowRequest,
        idempotency_key: str | None = None,
    ) -> WorkflowRun:
        org = self._runs.setdefault(run.organization_id, OrderedDict())
        org[run.id] = run
        if idempotency_key:
            self._idempotency.setdefault(run.organization_id, {})[idempotency_key] = run.id
        return run

    def get(self, organization_id: str, run_id: str) -> WorkflowRun | None:
        return self._runs.get(organization_id, {}).get(run_id)

    def list(self, organization_id: str, limit: int = 100) -> list[WorkflowRun]:
        org = self._runs.get(organization_id, OrderedDict())
        return list(reversed(list(org.values())))[:limit]

    def update(self, run: WorkflowRun) -> WorkflowRun:
        org = self._runs.setdefault(run.organization_id, OrderedDict())
        org[run.id] = run
        return run

    def append_step(self, organization_id: str, run_id: str, step: AgentStep) -> None:
        run = self.get(organization_id, run_id)
        if run is None:
            raise LookupError(run_id)
        run.steps.append(step)
        run.updated_at = datetime.utcnow()

    def append_decision(self, organization_id: str, run_id: str, decision: HumanDecision) -> None:
        # Decisions are appended via append_step on the in-memory path for simplicity.
        run = self.get(organization_id, run_id)
        if run is None:
            raise LookupError(run_id)
        run.steps.append(
            AgentStep(
                name="human_review",
                status="completed",
                summary=f"{decision.reviewer} submitted decision: {decision.decision}. {decision.notes}",
                started_at=datetime.utcnow(),
                completed_at=datetime.utcnow(),
            )
        )

    def find_by_idempotency_key(self, organization_id: str, key: str) -> WorkflowRun | None:
        run_id = self._idempotency.get(organization_id, {}).get(key)
        if run_id is None:
            return None
        return self.get(organization_id, run_id)


class InMemoryAuditWriter:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def write(
        self,
        organization_id: str,
        actor: str,
        action: str,
        target_id: str | None = None,
        target_type: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        self.events.append(
            {
                "organization_id": organization_id,
                "actor": actor,
                "action": action,
                "target_id": target_id,
                "target_type": target_type,
                "metadata": metadata or {},
                "created_at": datetime.utcnow().isoformat(),
            }
        )


def create_job_record(
    session: Session,
    organization_id: str,
    run_id: str,
    payload: dict,
    queue: str = "workflows",
    max_attempts: int = 3,
) -> JobRecord:
    job = JobRecord(
        organization_id=organization_id,
        run_id=run_id,
        payload=payload,
        queue=queue,
        max_attempts=max_attempts,
    )
    session.add(job)
    session.flush()
    return job


__all__ = [
    "AuditWriter",
    "InMemoryAuditWriter",
    "InMemoryWorkflowRepository",
    "SqlAuditWriter",
    "SqlWorkflowRepository",
    "WorkflowRepository",
    "create_job_record",
]
