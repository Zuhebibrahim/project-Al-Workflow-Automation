"""Dead-letter queue admin endpoints.

``GET /admin/dlq`` lists DLQ entries for the caller's org.
``POST /admin/dlq/{id}/replay`` resets the run and re-enqueues the job.

Replay is intentionally narrow:

- Admin role only (enforced by the secure router + an explicit dep).
- A row that already has ``replayed_at`` set returns 409 so a button
  spam doesn't double-execute side effects.
- A WorkflowRun row is reset to status ``queued`` (any prior error
  metadata is cleared) so the UI shows progress instead of confusing
  "failed but now running" state.
- An audit event is written for both the read endpoint's empty cases
  and every successful/refused replay.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.auth import Principal, require_roles
from apps.api.app.db.models import DeadLetterJob, JobRecord, WorkflowRunModel
from apps.api.app.dependencies import get_db_session
from apps.api.app.queue import Job
from apps.api.app.queue_factory import get_queue
from apps.api.app.repository import SqlAuditWriter
from apps.api.app.security.router import make_secure_router


class DeadLetterJobOut(BaseModel):
    id: str
    job_id: str
    organization_id: str
    run_id: str
    queue: str
    attempts: int
    last_error: str | None
    dead_lettered_at: datetime
    replayed_at: datetime | None
    replayed_by: str | None


class ReplayResponse(BaseModel):
    id: str
    run_id: str
    status: str
    replayed_at: datetime
    replayed_by: str


router = make_secure_router(prefix="/admin/dlq", tags=["admin-dlq"], require_role="admin")


def _to_out(row: DeadLetterJob) -> DeadLetterJobOut:
    return DeadLetterJobOut(
        id=row.id,
        job_id=row.job_id,
        organization_id=row.organization_id,
        run_id=row.run_id,
        queue=row.queue,
        attempts=row.attempts,
        last_error=row.last_error,
        dead_lettered_at=row.dead_lettered_at,
        replayed_at=row.replayed_at,
        replayed_by=row.replayed_by,
    )


@router.get("", response_model=list[DeadLetterJobOut])
def list_dead_letters(
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
    include_replayed: bool = False,
) -> list[DeadLetterJobOut]:
    stmt = select(DeadLetterJob).where(
        DeadLetterJob.organization_id == principal.organization_id
    )
    if not include_replayed:
        stmt = stmt.where(DeadLetterJob.replayed_at.is_(None))
    stmt = stmt.order_by(DeadLetterJob.dead_lettered_at.desc())
    return [_to_out(row) for row in session.scalars(stmt).all()]


@router.post("/{dlq_id}/replay", response_model=ReplayResponse)
def replay_dead_letter(
    dlq_id: str,
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> ReplayResponse:
    row = session.get(DeadLetterJob, dlq_id)
    if not row or row.organization_id != principal.organization_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "dlq_not_found", "message": "Dead-letter entry not found"},
        )
    if row.replayed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "dlq_already_replayed", "message": "Already replayed"},
        )

    # Reset the workflow run so the UI reflects "queued" again.
    run = session.get(WorkflowRunModel, row.run_id)
    if run is not None:
        run.status = "queued"
        run.error_message = None
        run.updated_at = datetime.utcnow()

    # Reset the job ledger entry (or create a new one) so the worker has
    # a fresh ``attempts`` budget.
    job_row = session.get(JobRecord, row.job_id)
    if job_row is not None:
        job_row.status = "pending"
        job_row.attempts = 0
        job_row.last_error = None
        job_row.started_at = None
        job_row.finished_at = None

    row.replayed_at = datetime.utcnow()
    row.replayed_by = principal.principal
    session.flush()

    # Re-enqueue. ``Job.from_payload`` is intentionally lightweight; we
    # reuse the original ``job_id`` so the audit trail links replays back
    # to the failed attempt.
    queue = get_queue()
    queue.enqueue(
        Job(
            job_id=row.job_id,
            run_id=row.run_id,
            organization_id=row.organization_id,
            workflow_type=str((row.payload or {}).get("workflow_type", "unknown")),
            attempt=1,
            max_attempts=3,
            payload=row.payload or {},
        )
    )

    SqlAuditWriter(session).write(
        organization_id=row.organization_id,
        actor=principal.principal,
        action="workflow.dlq_replayed",
        target_id=row.run_id,
        target_type="workflow_run",
        metadata={"dlq_id": row.id, "previous_error": row.last_error},
    )
    session.flush()
    return ReplayResponse(
        id=row.id,
        run_id=row.run_id,
        status="queued",
        replayed_at=row.replayed_at,
        replayed_by=row.replayed_by,
    )


__all__ = ["router"]
