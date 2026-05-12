"""Tests for the /auth/me identity endpoint and /admin/members listing.

These cover the principal-resolution paths that the new role-aware
frontend depends on:

* dev bearer token returns the configured ``AUTH_DEFAULT_ROLE``
* a freshly-issued API key with role ``member`` round-trips its role
* requests without credentials get 401 with the structured error shape
* ``/admin/members`` is admin-only and never leaks the key hash
"""

from __future__ import annotations

import pytest


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-token", "X-Organization-Id": "test-org"}


def test_auth_me_returns_admin_for_dev_token(client, admin_headers):
    response = client.get("/auth/me", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["organization_id"] == "test-org"
    assert body["role"] == "admin"
    assert body["principal"] == "dev-token"
    assert body["is_admin"] is True


def test_auth_me_returns_member_for_member_api_key(client, session):
    from apps.api.app.auth import ensure_organization, issue_api_key

    ensure_organization(session, "test-org")
    raw, _row = issue_api_key(
        session,
        organization_id="test-org",
        role="member",
        principal="member-user",
        label="member-key",
    )
    session.commit()

    response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {raw}", "X-Organization-Id": "test-org"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "member"
    assert body["principal"] == "member-user"
    assert body["is_admin"] is False


def test_auth_me_rejects_unauthorized(client):
    response = client.get("/auth/me")
    assert response.status_code == 401


def test_members_admin_lists_keys_without_hashes(client, session, admin_headers):
    from apps.api.app.auth import ensure_organization, issue_api_key

    ensure_organization(session, "test-org")
    issue_api_key(
        session,
        organization_id="test-org",
        role="reviewer",
        principal="rev-user",
        label="reviewer-key",
    )
    session.commit()

    response = client.get("/admin/members", headers=admin_headers)
    assert response.status_code == 200
    rows = response.json()
    assert isinstance(rows, list)
    assert any(r["role"] == "reviewer" and r["label"] == "reviewer-key" for r in rows)
    for row in rows:
        # Defence in depth: the response must never carry the hash, the
        # encrypted secret, or any reversible material.
        assert "key_hash" not in row
        assert "client_secret" not in row
        assert set(row.keys()) == {
            "id",
            "label",
            "role",
            "principal",
            "revoked",
            "created_at",
        }


def test_members_admin_rejects_non_admin(client, session):
    from apps.api.app.auth import ensure_organization, issue_api_key

    ensure_organization(session, "test-org")
    raw, _row = issue_api_key(
        session,
        organization_id="test-org",
        role="member",
        principal="member-user",
        label="member-key",
    )
    session.commit()

    response = client.get(
        "/admin/members",
        headers={"Authorization": f"Bearer {raw}", "X-Organization-Id": "test-org"},
    )
    assert response.status_code == 403
