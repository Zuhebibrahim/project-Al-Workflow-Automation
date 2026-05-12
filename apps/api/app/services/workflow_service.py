"""High-level workflow orchestration used by API routes and the worker."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from uuid import uuid4

from sqlalchemy.orm import Session

from apps.api.app.config import get_settings
from apps.api.app.db.models import JobRecord
from apps.api.app.observability.metrics_registry import get_metrics_registry
from apps.api.app.queue import Job
from apps.api.app.queue_factory import get_queue
from apps.api.app.repository import (
    SqlAuditWriter,
    SqlWorkflowRepository,
    create_job_record,
)
from apps.api.app.schemas import (
    AgentStep,
    HumanDecision,
    WorkflowRequest,
    WorkflowRun,
    WorkflowStatus,
)

logger = logging.getLogger(__name__)


class WorkflowService:
    """Coordinates workflow creation, queueing, execution, and review."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = SqlWorkflowRepository(session)
        self.audit = SqlAuditWriter(session)
        self.settings = get_settings()

    # --- API entry points ---------------------------------------------------

    def submit(
        self,
        request: WorkflowRequest,
        organization_id: str,
        principal: str,
    ) -> WorkflowRun:
        """Create a run, enqueue it for async execution, return immediately."""

        if request.idempotency_key:
            existing = self.repo.find_by_idempotency_key(organization_id, request.idempotency_key)
            if existing:
                return existing

        run = WorkflowRun(
            id=str(uuid4()),
            organization_id=organization_id,
            workflow_type=request.workflow_type,
            status=WorkflowStatus.queued,
            title=request.title,
            created_by=principal,
        )
        self.repo.create(run, request, idempotency_key=request.idempotency_key)
        create_job_record(
            self.session,
            organization_id=organization_id,
            run_id=run.id,
            payload={"request": request.model_dump(mode="json")},
            queue=self.settings.queue_name,
            max_attempts=self.settings.job_max_attempts,
        )
        self.audit.write(
            organization_id=organization_id,
            actor=principal,
            action="workflow.submitted",
            target_id=run.id,
            target_type="workflow_run",
            metadata={"workflow_type": request.workflow_type.value, "title": request.title},
        )
        get_metrics_registry().counter(
            "workflow_runs_submitted_total",
            "Workflow runs submitted via the API",
        ).inc(workflow_type=request.workflow_type.value, organization=organization_id)

        job = Job(
            job_id=str(uuid4()),
            run_id=run.id,
            organization_id=organization_id,
            workflow_type=request.workflow_type.value,
            max_attempts=self.settings.job_max_attempts,
            payload={"request": request.model_dump(mode="json")},
        )
        if self.settings.enable_async_execution:
            try:
                get_queue().enqueue(job)
            except Exception as exc:  # pragma: no cover - environmental
                logger.warning("Queue enqueue failed; falling back to sync execution: %s", exc)
                self._execute_inline(run.id, organization_id, request, principal)
        else:
            self._execute_inline(run.id, organization_id, request, principal)

        return self.repo.get(organization_id, run.id) or run

    def submit_decision(
        self,
        organization_id: str,
        run_id: str,
        decision: HumanDecision,
        principal: str,
    ) -> WorkflowRun:
        run = self.repo.get(organization_id, run_id)
        if not run:
            raise LookupError(run_id)
        if run.status != WorkflowStatus.waiting_for_human:
            raise ValueError("Workflow is not waiting for human review")

        self.repo.append_decision(organization_id, run_id, decision)
        self.repo.append_step(
            organization_id,
            run_id,
            AgentStep(
                name="human_review",
                status="completed",
                summary=(
                    f"{decision.reviewer} submitted decision: {decision.decision}. {decision.notes}"
                ),
                started_at=datetime.utcnow(),
                completed_at=datetime.utcnow(),
            ),
        )
        run = self.repo.get(organization_id, run_id)
        assert run is not None
        run.status = WorkflowStatus.completed
        run.updated_at = datetime.utcnow()
        self.repo.update(run)
        self.audit.write(
            organization_id=organization_id,
            actor=principal,
            action="workflow.decision",
            target_id=run_id,
            target_type="workflow_run",
            metadata={"decision": decision.decision, "reviewer": decision.reviewer},
        )
        return run

    # --- Worker entry point -------------------------------------------------

    def execute(self, organization_id: str, run_id: str, request: WorkflowRequest) -> WorkflowRun:
        from packages.agents.workflows import run_workflow

        start = time.monotonic()
        run = self.repo.get(organization_id, run_id)
        if not run:
            raise LookupError(run_id)
        run.status = WorkflowStatus.running
        run.updated_at = datetime.utcnow()
        self.repo.update(run)

        try:
            state = run_workflow(request)
        except Exception as exc:
            logger.exception("Workflow execution failed", extra={"run_id": run_id})
            run = self.repo.get(organization_id, run_id) or run
            run.status = WorkflowStatus.failed
            run.error_message = str(exc)
            run.updated_at = datetime.utcnow()
            self.repo.update(run)
            self.audit.write(
                organization_id=organization_id,
                actor="worker",
                action="workflow.failed",
                target_id=run_id,
                target_type="workflow_run",
                metadata={"error": str(exc)},
            )
            raise

        run = self.repo.get(organization_id, run_id) or run
        run.steps = state.steps
        run.result = state.result

        # Enforce mandatory approval gate: if any planned tool call belongs to a
        # connector that requires human approval (or is a high-impact one we
        # never auto-execute), force the run into waiting_for_human regardless
        # of confidence. This is the over-protect default.
        requires_approval = False
        if state.result is not None and state.result.tool_calls:
            try:
                from packages.connectors.registry import get_registry

                registry = get_registry()
                for tool_call in state.result.tool_calls:
                    connector_name = tool_call.tool_name.split(".", 1)[0]
                    connector = registry.get(connector_name)
                    if connector is None or connector.requires_approval:
                        requires_approval = True
                        break
            except Exception:  # pragma: no cover - defensive
                requires_approval = True

        if state.result is not None and requires_approval:
            state.result.requires_human_review = True
        run.result = state.result
        run.status = (
            WorkflowStatus.waiting_for_human
            if state.result and state.result.requires_human_review
            else WorkflowStatus.completed
        )
        run.updated_at = datetime.utcnow()
        elapsed = time.monotonic() - start
        self.repo.update(run)
        registry = get_metrics_registry()
        registry.counter(
            "workflow_runs_completed_total",
            "Workflow runs that finished a graph (completed or awaiting review)",
        ).inc(status=run.status.value, workflow_type=request.workflow_type.value)
        registry.histogram(
            "workflow_run_duration_seconds",
            "Duration of workflow run executions.",
        ).observe(elapsed)
        self.audit.write(
            organization_id=organization_id,
            actor="worker",
            action="workflow.completed",
            target_id=run_id,
            target_type="workflow_run",
            metadata={
                "status": run.status.value,
                "duration_ms": int(elapsed * 1000),
            },
        )
        return run

    def mark_job_running(self, job_id: str) -> None:
        job = self.session.get(JobRecord, job_id)
        if job:
            job.status = "running"
            job.attempts += 1
            job.started_at = datetime.utcnow()
            self.session.flush()

    def mark_job_finished(self, job_id: str, status: str = "completed", error: str | None = None) -> None:
        job = self.session.get(JobRecord, job_id)
        if job:
            job.status = status
            job.finished_at = datetime.utcnow()
            if error:
                job.last_error = error
            self.session.flush()

    # --- Helpers ------------------------------------------------------------

    def _execute_inline(
        self,
        run_id: str,
        organization_id: str,
        request: WorkflowRequest,
        principal: str,
    ) -> None:
        try:
            self.execute(organization_id, run_id, request)
        except Exception:
            pass

    def latest_run_by_status(self, organization_id: str, status: WorkflowStatus) -> WorkflowRun | None:
        for run in self.repo.list(organization_id, limit=200):
            if run.status == status:
                return run
        return None

    def list_runs(self, organization_id: str, limit: int = 100) -> list[WorkflowRun]:
        return self.repo.list(organization_id, limit=limit)

    def queue_backlog(self) -> int:
        from sqlalchemy import select

        stmt = select(JobRecord).where(JobRecord.status.in_(["pending", "running"]))
        return len(self.session.scalars(stmt).all())


__all__ = ["WorkflowService"]
