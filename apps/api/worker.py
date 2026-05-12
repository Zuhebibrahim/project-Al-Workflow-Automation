"""Workflow worker that consumes jobs from the queue and runs the agent graph."""

from __future__ import annotations

import argparse
import signal
import time
from datetime import datetime

from apps.api.app.config import get_settings
from apps.api.app.db.models import DeadLetterJob
from apps.api.app.db.session import init_engine, session_scope
from apps.api.app.observability.logging import (
    bind_correlation,
    clear_correlation,
    configure_logging,
    get_logger,
)
from apps.api.app.observability.metrics_registry import get_metrics_registry
from apps.api.app.observability.tracing import setup_tracing, traced
from apps.api.app.queue import Job
from apps.api.app.queue_factory import get_queue
from apps.api.app.repository import SqlAuditWriter
from apps.api.app.schemas import WorkflowRequest
from apps.api.app.services.workflow_service import WorkflowService

logger = get_logger("worker")
_shutdown = False


def _signal_handler(_signum, _frame):  # pragma: no cover
    global _shutdown
    _shutdown = True
    logger.info("worker.shutdown_requested")


def _record_dead_letter(job: Job, *, error: str) -> None:
    """Persist a DLQ row + audit event in a dedicated session.

    Using a fresh session keeps the write alive after the outer
    ``session_scope`` rolls back due to the worker re-raising. This is
    the same pattern :func:`apps.api.app.auth._record_auth_failure`
    uses for failed-auth audit events.
    """

    from apps.api.app.db.session import get_session_factory

    factory = get_session_factory()
    try:
        with factory() as session:
            session.add(
                DeadLetterJob(
                    job_id=job.job_id,
                    organization_id=job.organization_id,
                    run_id=job.run_id,
                    queue="workflows",
                    attempts=job.attempt,
                    last_error=error,
                    payload=job.payload or {},
                    dead_lettered_at=datetime.utcnow(),
                )
            )
            SqlAuditWriter(session).write(
                organization_id=job.organization_id,
                actor="worker",
                action="workflow.dead_letter",
                target_id=job.run_id,
                target_type="workflow_run",
                metadata={"attempt": job.attempt, "error": error},
            )
            session.commit()
    except Exception as exc:  # pragma: no cover - best-effort
        logger.warning("worker.dlq_persist_failed", extra={"error": str(exc)})


def _process_job(job: Job) -> None:
    bind_correlation(
        job_id=job.job_id,
        run_id=job.run_id,
        organization_id=job.organization_id,
        workflow_type=job.workflow_type,
        attempt=job.attempt,
    )
    with traced(
        "worker.process_job",
        run_id=job.run_id,
        workflow_type=job.workflow_type,
        attempt=job.attempt,
    ):
        with session_scope() as session:
            service = WorkflowService(session)
            audit = SqlAuditWriter(session)
            payload = job.payload or {}
            request_data = payload.get("request")
            if request_data is None:
                logger.error("worker.invalid_payload", extra={"payload": payload})
                return
            request = WorkflowRequest.model_validate(request_data)
            try:
                service.execute(job.organization_id, job.run_id, request)
            except Exception as exc:  # noqa: BLE001 - reported via audit + retry
                will_dead_letter = job.attempt >= job.max_attempts
                if not will_dead_letter:
                    audit.write(
                        organization_id=job.organization_id,
                        actor="worker",
                        action="workflow.retry",
                        target_id=job.run_id,
                        target_type="workflow_run",
                        metadata={"attempt": job.attempt, "error": str(exc)},
                    )
                    job.attempt += 1
                    queue = get_queue()
                    queue.enqueue(job)
                else:
                    queue = get_queue()
                    queue.dead_letter(job, error=str(exc))
                    # Persist DLQ + audit in a dedicated session so the
                    # outer rollback does not wipe them out.
                    _record_dead_letter(job, error=str(exc))
                    try:
                        get_metrics_registry().counter(
                            "worker_dead_letter_total",
                            "Jobs that exhausted retries and were moved to the DLQ.",
                        ).inc(workflow_type=job.workflow_type, organization=job.organization_id)
                    except Exception:  # pragma: no cover - metrics best-effort
                        pass
                raise
    clear_correlation()


def run_forever(poll_timeout: float = 5.0, idle_sleep: float = 0.2) -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=(settings.log_format == "json"))
    setup_tracing("workflow-worker")
    init_engine()
    queue = get_queue()
    logger.info("worker.start", extra={"queue": settings.queue_name})

    signal.signal(signal.SIGTERM, _signal_handler)
    signal.signal(signal.SIGINT, _signal_handler)

    while not _shutdown:
        try:
            job = queue.dequeue(timeout=poll_timeout)
        except Exception as exc:  # pragma: no cover - environmental
            logger.warning("worker.dequeue_failed", extra={"error": str(exc)})
            time.sleep(idle_sleep)
            continue

        if job is None:
            time.sleep(idle_sleep)
            continue
        try:
            _process_job(job)
        except Exception as exc:
            logger.exception("worker.job_failed", extra={"job_id": job.job_id, "error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Workflow worker")
    parser.add_argument("--once", action="store_true", help="Process one job then exit")
    args = parser.parse_args()
    if args.once:
        settings = get_settings()
        configure_logging(level=settings.log_level, json_output=(settings.log_format == "json"))
        setup_tracing("workflow-worker")
        init_engine()
        job = get_queue().dequeue(timeout=1.0)
        if job:
            _process_job(job)
        return
    run_forever()


if __name__ == "__main__":
    main()
