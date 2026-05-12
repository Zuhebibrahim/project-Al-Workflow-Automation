from apps.api.app.auth import (
    Principal,
    authenticate,
    ensure_organization,
    issue_api_key,
)


def test_principal_role_hierarchy():
    admin = Principal(organization_id="x", role="admin", principal="kai")
    assert admin.has_role("reviewer") is True
    assert admin.has_role("member") is True

    viewer = Principal(organization_id="x", role="viewer", principal="alex")
    assert viewer.has_role("admin") is False


def test_dev_token_works_in_local(session):
    ensure_organization(session, "test-org")
    principal = authenticate(session, "test-token", org_header="test-org")
    assert principal.organization_id == "test-org"
    assert principal.role == "admin"


def test_issued_api_key_authenticates(session):
    ensure_organization(session, "test-org")
    raw, record = issue_api_key(session, "test-org", role="member", principal="svc")
    session.commit()
    principal = authenticate(session, raw)
    assert principal.api_key_id == record.id
    assert principal.role == "member"


def test_invalid_token_rejected(session):
    ensure_organization(session, "test-org")
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as excinfo:
        authenticate(session, "bogus-token")
    assert excinfo.value.status_code == 401
