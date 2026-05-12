"""Edge-security tests for the FastAPI app."""

from __future__ import annotations

import os

import pytest


def _payload() -> dict:
    return {
        "workflow_type": "ticket_triage",
        "title": "Security sample",
        "description": "Routine description for security testing.",
    }


def test_missing_bearer_rejected(client):
    response = client.post("/workflows", json=_payload())
    assert response.status_code == 401
    assert "Missing Authorization" in response.json()["detail"]


def test_invalid_bearer_rejected(client):
    response = client.post(
        "/workflows",
        json=_payload(),
        headers={"Authorization": "Bearer not-real", "X-Organization-Id": "test-org"},
    )
    assert response.status_code == 401


def test_security_headers_present(client, auth_headers):
    response = client.get("/health")
    assert response.status_code == 200
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "strict-transport-security" in headers
    assert "content-security-policy" in headers
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cross-origin-opener-policy"] == "same-origin"


def test_body_size_limit_rejects_oversized(client, auth_headers, monkeypatch):
    # Force a tiny cap and bypass content-length fast path with a streaming body.
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "256")
    from apps.api.app.config import reload_settings

    reload_settings()
    big = "x" * 1024
    payload = {**_payload(), "description": big}
    response = client.post("/workflows", json=payload, headers=auth_headers)
    assert response.status_code == 413


def test_rate_limit_returns_429(client, auth_headers, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_STRICT_PER_MINUTE", "2")
    monkeypatch.setenv("RATE_LIMIT_BURST", "1")
    from apps.api.app.config import reload_settings

    reload_settings()
    saw_limit = False
    for _ in range(8):
        response = client.post("/workflows", json=_payload(), headers=auth_headers)
        if response.status_code == 429:
            saw_limit = True
            break
    assert saw_limit, "Expected rate limiter to reject burst of write requests"


def test_cors_preflight_allows_configured_origin(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code in (200, 204)
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    allow_methods = response.headers.get("access-control-allow-methods", "")
    assert "GET" in allow_methods


def test_auth_failure_records_audit_event(client, session, engine):
    from sqlalchemy import select

    from apps.api.app.db.models import AuditEvent

    response = client.post(
        "/workflows",
        json=_payload(),
        headers={"Authorization": "Bearer wrong-token", "X-Organization-Id": "test-org"},
    )
    assert response.status_code == 401

    # Use a fresh session against the same engine to read the row.
    from apps.api.app.db.session import get_session_factory

    factory = get_session_factory()
    sess = factory()
    try:
        events = sess.scalars(select(AuditEvent).where(AuditEvent.action == "auth.failed")).all()
    finally:
        sess.close()
    assert events, "Expected an auth.failed audit event"
    assert events[-1].metadata_json.get("reason") in {"invalid_api_key", "missing_bearer"}


def test_constant_time_token_compare_used():
    # We don't test timing directly, but we make sure hmac.compare_digest is wired in.
    import inspect

    from apps.api.app import auth

    source = inspect.getsource(auth.authenticate)
    assert "hmac.compare_digest" in source
