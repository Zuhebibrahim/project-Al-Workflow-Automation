from uuid import uuid4

from apps.api.app.repository import SqlWorkflowRepository
from apps.api.app.schemas import (
    AgentStep,
    WorkflowRequest,
    WorkflowRun,
    WorkflowStatus,
    WorkflowType,
)


def _make_run(org: str = "test-org") -> tuple[WorkflowRun, WorkflowRequest]:
    request = WorkflowRequest(
        workflow_type=WorkflowType.ticket_triage,
        title="Repo test",
        description="ensure repository roundtrip works",
    )
    run = WorkflowRun(
        id=str(uuid4()),
        organization_id=org,
        workflow_type=WorkflowType.ticket_triage,
        status=WorkflowStatus.queued,
        title="Repo test",
    )
    return run, request


def test_repository_roundtrip(session):
    repo = SqlWorkflowRepository(session)
    run, request = _make_run()
    repo.create(run, request)
    session.commit()
    fetched = repo.get(run.organization_id, run.id)
    assert fetched is not None
    assert fetched.title == run.title


def test_repository_appends_steps(session):
    repo = SqlWorkflowRepository(session)
    run, request = _make_run()
    repo.create(run, request)
    repo.append_step(
        run.organization_id,
        run.id,
        AgentStep(name="intake", status="completed", summary="normalized request"),
    )
    session.commit()
    fetched = repo.get(run.organization_id, run.id)
    assert fetched is not None
    assert any(step.name == "intake" for step in fetched.steps)


def test_idempotency_key_lookup(session):
    repo = SqlWorkflowRepository(session)
    run, request = _make_run()
    repo.create(run, request, idempotency_key="abc")
    session.commit()
    again = repo.find_by_idempotency_key(run.organization_id, "abc")
    assert again is not None
    assert again.id == run.id
