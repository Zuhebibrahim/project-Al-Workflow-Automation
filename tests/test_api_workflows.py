def test_health_unauthenticated(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_workflows_require_auth(client):
    response = client.get("/workflows")
    assert response.status_code == 401


def test_create_workflow_and_decision_roundtrip(client, auth_headers):
    response = client.post(
        "/workflows",
        json={
            "workflow_type": "ticket_triage",
            "title": "Billing renewal failure",
            "description": "Urgent renewal billing failure for enterprise customer.",
            "priority": "high",
            "payload": {"ticket_id": "TCK-1"},
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] in {"waiting_for_human", "completed"}
    run_id = run["id"]
    assert run["result"]["structured_output"]["queue"] == "revenue_operations"

    detail = client.get(f"/workflows/{run_id}", headers=auth_headers)
    assert detail.status_code == 200

    if run["status"] == "waiting_for_human":
        decision = client.post(
            f"/workflows/{run_id}/decision",
            json={"decision": "approve", "reviewer": "kai@example", "notes": "ok"},
            headers=auth_headers,
        )
        assert decision.status_code == 200
        assert decision.json()["status"] == "completed"


def test_idempotency_key_returns_same_run(client, auth_headers):
    payload = {
        "workflow_type": "ticket_triage",
        "title": "Dup ticket",
        "description": "Urgent renewal billing failure for enterprise customer.",
        "idempotency_key": "ticket-1",
    }
    first = client.post("/workflows", json=payload, headers=auth_headers).json()
    second = client.post("/workflows", json=payload, headers=auth_headers).json()
    assert first["id"] == second["id"]


def test_tenant_isolation(client, auth_headers):
    other = {"Authorization": "Bearer test-token", "X-Organization-Id": "other-org"}
    created = client.post(
        "/workflows",
        json={
            "workflow_type": "approval",
            "title": "Other tenant approval",
            "description": "Approve $1,000 standard credit.",
        },
        headers=other,
    ).json()
    response = client.get(f"/workflows/{created['id']}", headers=auth_headers)
    assert response.status_code == 404
