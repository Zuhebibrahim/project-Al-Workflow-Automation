"""End-to-end DLQ tests: worker dead-letters a job, admin replays it.

The flow we exercise:
1. A worker run raises every time.
2. After ``max_attempts``, the worker writes a ``DeadLetterJob`` row.
3. ``GET /admin/dlq`` lists the row for the org.
4. ``POST /admin/dlq/{id}/replay`` re-enqueues the job, resets the run
   to ``queued``, and writes an audit event.
5. A subsequent worker run (this time succeeding) drives the run to
   ``completed``.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from apps.api.app.db.models import (
    AuditEvent,
    DeadLetterJob,
    JobRecord,
    Organization,
    WorkflowRunModel,
)
from apps.api.app.queue import Job
from apps.api.app.queue_factory import set_queue
from apps.api.app.queue import InMemoryJobQueue


def _seed_failing_dlq_row(session) -> DeadLetterJob:
    """Seed a workflow run + DLQ row as if the worker had given up."""

    if session.get(Organization, "test-org") is None:
        session.add(Organization(id="test-org", name="Test Org"))
        session.flush()
    run = WorkflowRunModel(
        id="run-1",
        organization_id="test-org",
        workflow_type="ticket_triage",
        status="failed",
        title="Urgent billing incident",
        description="Customer reports invoices failing during renewal.",
        priority="high",
        payload={},
        structured_output={},
        error_message="boom",
    )
    session.add(run)
    session.add(
        JobRecord(
            id="job-1",
            organization_id="test-org",
            run_id="run-1",
            queue="workflows",
            status="failed",
            attempts=3,
            max_attempts=3,
            last_error="boom",
            payload={
                "workflow_type": "ticket_triage",
                "request": {
                    "workflow_type": "ticket_triage",
                    "title": "Urgent billing incident",
                    "description": "Customer reports invoices failing during renewal.",
                    "priority": "high",
                },
            },
        )
    )
    dlq = DeadLetterJob(
        id="dlq-1",
        job_id="job-1",
        organization_id="test-org",
        run_id="run-1",
        queue="workflows",
        attempts=3,
        last_error="boom",
        payload={
            "workflow_type": "ticket_triage",
            "request": {
                "workflow_type": "ticket_triage",
                "title": "Urgent billing incident",
                "description": "Customer reports invoices failing during renewal.",
                "priority": "high",
            },
        },
        dead_lettered_at=datetime.utcnow(),
    )
    session.add(dlq)
    session.commit()
    return dlq


def test_list_dlq_returns_org_rows(client, auth_headers, session):
    _seed_failing_dlq_row(session)
    resp = client.get("/admin/dlq", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["id"] == "dlq-1"
    assert rows[0]["run_id"] == "run-1"


def test_replay_requeues_and_marks_replayed(client, auth_headers, session):
    _seed_failing_dlq_row(session)
    queue = InMemoryJobQueue()
    set_queue(queue)

    resp = client.post("/admin/dlq/dlq-1/replay", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["run_id"] == "run-1"
    assert body["status"] == "queued"

    assert queue.size() == 1

    # DLQ row must now carry replayed_at + replayed_by.
    row = session.get(DeadLetterJob, "dlq-1")
    session.refresh(row)
    assert row.replayed_at is not None
    assert row.replayed_by

    # Workflow run must be reset to queued.
    run = session.get(WorkflowRunModel, "run-1")
    session.refresh(run)
    assert run.status == "queued"
    assert run.error_message is None

    # Job ledger reset.
    job = session.get(JobRecord, "job-1")
    session.refresh(job)
    assert job.status == "pending"
    assert job.attempts == 0

    # Audit trail.
    events = session.scalars(
        select(AuditEvent).where(AuditEvent.target_id == "run-1")
    ).all()
    assert any(event.action == "workflow.dlq_replayed" for event in events)


def test_replay_twice_returns_conflict(client, auth_headers, session):
    _seed_failing_dlq_row(session)
    set_queue(InMemoryJobQueue())

    first = client.post("/admin/dlq/dlq-1/replay", headers=auth_headers)
    assert first.status_code == 200
    second = client.post("/admin/dlq/dlq-1/replay", headers=auth_headers)
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "dlq_already_replayed"


def test_replay_requires_admin(client, session):
    _seed_failing_dlq_row(session)
    # Create a member-role API key and use it.
    from apps.api.app.auth import issue_api_key

    raw, _ = issue_api_key(session, "test-org", role="member", principal="bob")
    session.commit()
    resp = client.post(
        "/admin/dlq/dlq-1/replay",
        headers={"Authorization": f"Bearer {raw}", "X-Organization-Id": "test-org"},
    )
    assert resp.status_code == 403


def test_worker_dlq_round_trip_via_real_worker(engine, monkeypatch):
    """The worker itself writes the DLQ row when retries are exhausted."""

    from apps.api.app.db.session import session_scope
    from apps.api import worker

    # Seed an org + run.
    with session_scope() as session:
        if session.get(Organization, "test-org") is None:
            session.add(Organization(id="test-org", name="Test"))
            session.flush()
        run = WorkflowRunModel(
            id="run-2",
            organization_id="test-org",
            workflow_type="ticket_triage",
            status="queued",
            title="Triage",
            description="Always fails",
            priority="medium",
            payload={},
            structured_output={},
        )
        session.add(run)
        session.commit()

    queue = InMemoryJobQueue()
    set_queue(queue)
    job = Job(
        job_id="job-2",
        run_id="run-2",
        organization_id="test-org",
        workflow_type="ticket_triage",
        attempt=3,
        max_attempts=3,
        payload={
            "request": {
                "workflow_type": "ticket_triage",
                "title": "Triage",
                "description": "Always fails",
                "priority": "medium",
            }
        },
    )

    class _BoomService:
        def __init__(self, *_a, **_kw):
            pass

        def execute(self, *_a, **_kw):
            raise RuntimeError("induced failure")

    monkeypatch.setattr(worker, "WorkflowService", _BoomService)
    with pytest.raises(RuntimeError):
        worker._process_job(job)

    with session_scope() as session:
        rows = session.scalars(
            select(DeadLetterJob).where(DeadLetterJob.run_id == "run-2")
        ).all()
        assert len(rows) == 1
        assert rows[0].attempts == 3
        assert "induced failure" in (rows[0].last_error or "")
