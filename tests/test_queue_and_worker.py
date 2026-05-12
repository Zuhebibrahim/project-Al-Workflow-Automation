
from apps.api.app.queue import InMemoryJobQueue, Job
from apps.api.app.queue_factory import reset_queue, set_queue


def test_in_memory_queue_roundtrip():
    queue = InMemoryJobQueue()
    job = Job(
        job_id="j1",
        run_id="r1",
        organization_id="test-org",
        workflow_type="ticket_triage",
        max_attempts=2,
        payload={"x": 1},
    )
    queue.enqueue(job)
    assert queue.size() == 1
    fetched = queue.dequeue(timeout=0.1)
    assert fetched is not None
    assert fetched.run_id == "r1"
    queue.dead_letter(job, "boom")
    assert len(queue.dead_letters) == 1


def test_worker_processes_job(engine):
    """End-to-end: API enqueues, worker picks up and updates run status."""

    import os

    from fastapi.testclient import TestClient

    from apps.api.app.config import reload_settings
    from apps.api.app.main import app
    from apps.api.app.queue import InMemoryJobQueue

    os.environ["ENABLE_ASYNC_EXECUTION"] = "true"
    reload_settings()

    queue = InMemoryJobQueue()
    set_queue(queue)

    with TestClient(app) as client:
        response = client.post(
            "/workflows",
            json={
                "workflow_type": "ticket_triage",
                "title": "Async ticket",
                "description": "Urgent renewal billing failure",
                "priority": "high",
            },
            headers={"Authorization": "Bearer test-token", "X-Organization-Id": "test-org"},
        )
        assert response.status_code == 201
        run_id = response.json()["id"]
        assert queue.size() == 1

        from apps.api.worker import _process_job

        _process_job(queue.dequeue(timeout=0.1))

        run = client.get(
            f"/workflows/{run_id}",
            headers={"Authorization": "Bearer test-token", "X-Organization-Id": "test-org"},
        ).json()
        assert run["status"] in {"waiting_for_human", "completed"}
        assert run["result"]["structured_output"]["queue"] == "revenue_operations"

    os.environ["ENABLE_ASYNC_EXECUTION"] = "false"
    reload_settings()
    reset_queue()
