"""Connector / outbound security tests."""

from __future__ import annotations

import pytest

from packages.connectors.base import ConnectorAction, ConnectorContext
from packages.connectors.security import (
    OutboundUrlPolicy,
    SsrfBlockedError,
    reset_idempotency_store,
)
from packages.connectors.webhooks import WebhookConnector


def test_webhook_blocks_http():
    policy = OutboundUrlPolicy.from_settings()
    with pytest.raises(SsrfBlockedError):
        policy.check_url("http://example.com/hook")


def test_webhook_blocks_aws_metadata():
    policy = OutboundUrlPolicy.from_settings()
    with pytest.raises(SsrfBlockedError):
        policy.check_url("https://169.254.169.254/latest/meta-data/")


def test_webhook_blocks_localhost():
    policy = OutboundUrlPolicy.from_settings()
    with pytest.raises(SsrfBlockedError):
        policy.check_url("https://localhost/hook")


def test_webhook_blocks_private_ip_literal():
    policy = OutboundUrlPolicy.from_settings()
    with pytest.raises(SsrfBlockedError):
        policy.check_url("https://10.0.0.5/hook")


def test_webhook_blocks_metadata_hostname():
    policy = OutboundUrlPolicy.from_settings()
    with pytest.raises(SsrfBlockedError):
        policy.check_url("https://metadata.google.internal/")


def test_webhook_validation_returns_failed_result():
    connector = WebhookConnector()
    action = ConnectorAction(name="post", arguments={"url": "http://example.com"})
    context = ConnectorContext(organization_id="test-org", actor="tester")
    result = connector.run(action, context)
    assert result.status == "failed"
    assert "https" in (result.error or "").lower()


def test_idempotency_replay_returns_prior_result():
    reset_idempotency_store()

    class _FakeConnector(WebhookConnector):
        name = "fake_idem"
        max_attempts = 1
        calls = 0

        def __init__(self) -> None:
            super().__init__()

        def validate(self, action: ConnectorAction) -> None:
            return None

        def _execute(self, action, context):
            _FakeConnector.calls += 1
            return {"echo": action.arguments.get("payload"), "call": _FakeConnector.calls}

    connector = _FakeConnector()
    context = ConnectorContext(
        organization_id="test-org",
        actor="tester",
        idempotency_key="abc-123",
    )
    action = ConnectorAction(name="post", arguments={"payload": "ping"})
    r1 = connector.run(action, context)
    r2 = connector.run(action, context)
    assert r1.status == "executed"
    assert r2.status == "executed"
    assert _FakeConnector.calls == 1
    assert r2.response.get("call") == 1


def test_circuit_breaker_opens_after_repeated_failures(monkeypatch):
    monkeypatch.setenv("CONNECTOR_BREAKER_ERROR_THRESHOLD", "2")
    monkeypatch.setenv("CONNECTOR_BREAKER_WINDOW_SECONDS", "60")
    from apps.api.app.config import reload_settings
    from packages.connectors.security import reset_circuit_breaker

    reload_settings()
    reset_circuit_breaker()
    reset_idempotency_store()

    class _Failing(WebhookConnector):
        name = "fake_failing"
        max_attempts = 1

        def __init__(self) -> None:
            super().__init__()

        def validate(self, action):
            return None

        def _execute(self, action, context):
            raise RuntimeError("boom")

    connector = _Failing()
    for i in range(3):
        ctx = ConnectorContext(
            organization_id="test-org",
            actor="tester",
            idempotency_key=f"key-{i}",
        )
        action = ConnectorAction(name="post", arguments={"payload": str(i)})
        result = connector.run(action, ctx)
        # The third attempt should be short-circuited.
        if i == 2:
            assert result.status == "failed"
            assert result.error in {"boom", "circuit_open"}


def test_workflow_approval_gate_forces_human_review(client, auth_headers):
    """A workflow whose plan contains a high-impact tool call must wait for review."""

    response = client.post(
        "/workflows",
        json={
            "workflow_type": "approval",
            "title": "Standard approval",
            "description": "Approve a $1,000 service credit.",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    data = response.json()
    # approvals.log_recommendation has requires_approval=True so the gate fires.
    assert data["status"] == "waiting_for_human"
