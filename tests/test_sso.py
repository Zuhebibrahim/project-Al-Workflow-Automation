"""Per-tenant OIDC SSO tests: JWT/JWKS, role mapping, session lifecycle.

We stand up a synthetic IdP entirely in-memory so the tests do not need
any external service. ``_StubHttp`` is a drop-in for the ``httpx.Client``
the real flow uses: it serves the discovery doc, the JWKS, and the token
endpoint, signing tokens with a freshly generated RSA key.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


# ---------------------------------------------------------------------------
# Stub IdP infrastructure
# ---------------------------------------------------------------------------


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@dataclass
class _StubResponse:
    status_code: int
    payload: dict | None = None

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"stub idp returned {self.status_code}")

    def json(self) -> dict:
        return self.payload or {}


class _StubIdP:
    """A minimal RS256 IdP backed by a freshly generated keypair."""

    def __init__(self, issuer: str = "https://idp.example.com") -> None:
        self.issuer = issuer.rstrip("/")
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "stub-key-1"
        public = self.private_key.public_key().public_numbers()
        self.jwk = {
            "kty": "RSA",
            "kid": self.kid,
            "alg": "RS256",
            "use": "sig",
            "n": _b64url(public.n.to_bytes((public.n.bit_length() + 7) // 8, "big")),
            "e": _b64url(public.e.to_bytes((public.e.bit_length() + 7) // 8, "big")),
        }
        self.pending_codes: dict[str, dict] = {}
        self.next_id_token_overrides: dict = {}

    # --- IdP helpers ---------------------------------------------------

    def issue_code(self, claims: dict) -> str:
        code = f"code_{len(self.pending_codes) + 1}_{int(time.time())}"
        self.pending_codes[code] = claims
        return code

    def build_id_token(self, claims: dict, *, alg: str = "RS256") -> str:
        header = {"alg": alg, "kid": self.kid, "typ": "JWT"}
        header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        payload_b64 = _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        signature = self.private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return f"{header_b64}.{payload_b64}.{_b64url(signature)}"

    # --- httpx.Client interface ----------------------------------------

    def get(self, url: str, **_: object) -> _StubResponse:
        if url == f"{self.issuer}/.well-known/openid-configuration":
            return _StubResponse(
                200,
                {
                    "issuer": self.issuer,
                    "authorization_endpoint": f"{self.issuer}/auth",
                    "token_endpoint": f"{self.issuer}/token",
                    "jwks_uri": f"{self.issuer}/jwks.json",
                },
            )
        if url.endswith("/jwks.json"):
            return _StubResponse(200, {"keys": [self.jwk]})
        return _StubResponse(404, {})

    def post(self, url: str, data: dict | None = None, **_: object) -> _StubResponse:
        if url == f"{self.issuer}/token":
            code = (data or {}).get("code")
            if code not in self.pending_codes:
                return _StubResponse(400, {"error": "invalid_grant"})
            claims = {**self.pending_codes.pop(code), **self.next_id_token_overrides}
            self.next_id_token_overrides = {}
            return _StubResponse(200, {"id_token": self.build_id_token(claims)})
        return _StubResponse(404, {})


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def stub_idp() -> _StubIdP:
    return _StubIdP()


@pytest.fixture
def oidc_flow(stub_idp: _StubIdP):
    from apps.api.app.sso.oidc import OidcFlow
    from apps.api.app.sso.routes import reset_oidc_flow, set_oidc_flow

    reset_oidc_flow()
    flow = OidcFlow(
        callback_base_url="https://api.test",
        session_lifetime_seconds=3600,
        state_lifetime_seconds=300,
        discovery_cache_seconds=60,
        http=stub_idp,  # duck-typed against httpx.Client.get/.post
    )
    set_oidc_flow(flow)
    yield flow
    reset_oidc_flow()


@pytest.fixture
def configured_provider(client, auth_headers, stub_idp: _StubIdP):
    """Install an OIDC provider config for the test-org via the admin route."""

    payload = {
        "organization_id": "test-org",
        "issuer": stub_idp.issuer,
        "client_id": "client-test",
        "client_secret": "shh-secret",
        "audience": "client-test",
        "scopes": "openid email profile",
        "email_claim": "email",
        "role_claim": "roles",
        "role_mapping": {"workflow-admin": "admin", "workflow-reviewer": "reviewer"},
        "default_role": None,
        "jit_provision": True,
        "enabled": True,
    }
    resp = client.put("/admin/sso/oidc", headers=auth_headers, json=payload)
    assert resp.status_code == 200, resp.text
    return payload


# ---------------------------------------------------------------------------
# Discovery + JWT verification
# ---------------------------------------------------------------------------


def test_discovery_doc_is_cached(oidc_flow, stub_idp):
    doc_a = oidc_flow.get_discovery(stub_idp.issuer)
    doc_b = oidc_flow.get_discovery(stub_idp.issuer)
    assert doc_a is doc_b
    assert doc_a.authorization_endpoint.endswith("/auth")
    assert doc_a.jwks[0]["kid"] == stub_idp.kid


def test_id_token_signature_must_verify(oidc_flow, stub_idp):
    from apps.api.app.sso.oidc import OidcError, OidcProviderConfig

    provider = OidcProviderConfig(
        organization_id="test-org",
        issuer=stub_idp.issuer,
        client_id="client-test",
        client_secret="shh",
        audience="client-test",
        scopes="openid",
        email_claim="email",
        role_claim="roles",
        role_mapping={},
        default_role="member",
        jit_provision=True,
    )
    now = int(time.time())
    good = stub_idp.build_id_token(
        {
            "iss": stub_idp.issuer,
            "sub": "user-1",
            "aud": "client-test",
            "exp": now + 3600,
            "iat": now,
            "email": "alice@example.com",
            "roles": ["workflow-admin"],
        }
    )
    # Reach into the private helper because we want to assert verification
    # in isolation; the full ``exchange_code`` path is exercised below.
    doc = oidc_flow.get_discovery(stub_idp.issuer)
    claims = oidc_flow._verify_id_token(good, provider=provider, discovery=doc)
    assert claims["sub"] == "user-1"

    # Tamper with the payload (re-encode without re-signing) -> rejection.
    header, payload, sig = good.split(".")
    decoded = json.loads(base64.urlsafe_b64decode(payload + "===").decode("utf-8"))
    decoded["email"] = "mallory@evil.com"
    tampered_payload = base64.urlsafe_b64encode(
        json.dumps(decoded, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    tampered = f"{header}.{tampered_payload}.{sig}"
    with pytest.raises(OidcError):
        oidc_flow._verify_id_token(tampered, provider=provider, discovery=doc)


def test_id_token_alg_none_rejected(oidc_flow, stub_idp):
    from apps.api.app.sso.oidc import OidcError, OidcProviderConfig

    provider = OidcProviderConfig(
        organization_id="test-org",
        issuer=stub_idp.issuer,
        client_id="client-test",
        client_secret="shh",
        audience="client-test",
        scopes="openid",
        email_claim="email",
        role_claim=None,
        role_mapping={},
        default_role="member",
        jit_provision=True,
    )
    doc = oidc_flow.get_discovery(stub_idp.issuer)
    header = {"alg": "none", "typ": "JWT"}
    payload = {"iss": stub_idp.issuer, "aud": "client-test", "exp": int(time.time()) + 60}
    token = ".".join(
        [
            _b64url(json.dumps(header).encode("utf-8")),
            _b64url(json.dumps(payload).encode("utf-8")),
            "",
        ]
    )
    with pytest.raises(OidcError):
        oidc_flow._verify_id_token(token, provider=provider, discovery=doc)


# ---------------------------------------------------------------------------
# Role mapping
# ---------------------------------------------------------------------------


def test_role_mapping_resolves_first_match():
    from apps.api.app.sso.oidc import map_oidc_claims_to_role

    role = map_oidc_claims_to_role(
        {"roles": ["other", "workflow-admin"]},
        role_claim="roles",
        mapping={"workflow-admin": "admin", "workflow-reviewer": "reviewer"},
        default_role=None,
    )
    assert role == "admin"


def test_role_mapping_falls_back_to_default():
    from apps.api.app.sso.oidc import map_oidc_claims_to_role

    role = map_oidc_claims_to_role(
        {"roles": ["unknown"]},
        role_claim="roles",
        mapping={"workflow-admin": "admin"},
        default_role="member",
    )
    assert role == "member"


def test_role_mapping_denies_when_no_match_and_no_default():
    from apps.api.app.sso.oidc import OidcError, map_oidc_claims_to_role

    with pytest.raises(OidcError):
        map_oidc_claims_to_role(
            {"roles": ["unknown"]},
            role_claim="roles",
            mapping={"workflow-admin": "admin"},
            default_role=None,
        )


# ---------------------------------------------------------------------------
# End-to-end login round-trip via the API
# ---------------------------------------------------------------------------


def _login_and_callback(client, oidc_flow, stub_idp, claims):
    """Drive ``/login`` then ``/callback`` and return the response."""

    login = client.get("/auth/oidc/test-org/login", follow_redirects=False)
    assert login.status_code == 302
    location = login.headers["location"]
    # Pull the state out of the authorize URL so we can replay it.
    state_param = next(part for part in location.split("?", 1)[1].split("&") if part.startswith("state="))
    state = state_param.split("=", 1)[1]

    code = stub_idp.issue_code(claims)
    return client.get(
        f"/auth/oidc/test-org/callback?code={code}&state={state}",
        follow_redirects=False,
    )


def test_callback_sets_session_cookie_and_authorizes_subsequent_request(
    client, oidc_flow, stub_idp, configured_provider
):
    now = int(time.time())
    claims = {
        "iss": stub_idp.issuer,
        "sub": "user-1",
        "aud": "client-test",
        "exp": now + 3600,
        "iat": now,
        "email": "alice@acme.test",
        "roles": ["workflow-admin"],
    }
    response = _login_and_callback(client, oidc_flow, stub_idp, claims)
    assert response.status_code == 302, response.text
    cookie = response.cookies.get("wf_session")
    assert cookie, "expected wf_session cookie to be set"

    # The cookie alone is enough to authenticate the subsequent request.
    me = client.get("/workflows", cookies={"wf_session": cookie})
    assert me.status_code == 200


def test_callback_rejects_when_role_unmapped(
    client, oidc_flow, stub_idp, configured_provider
):
    now = int(time.time())
    response = _login_and_callback(
        client,
        oidc_flow,
        stub_idp,
        {
            "iss": stub_idp.issuer,
            "sub": "user-2",
            "aud": "client-test",
            "exp": now + 3600,
            "iat": now,
            "email": "bob@acme.test",
            "roles": ["random-role"],
        },
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == "oidc_role_unmapped"


def test_state_replay_rejected(client, oidc_flow, stub_idp, configured_provider):
    now = int(time.time())
    claims = {
        "iss": stub_idp.issuer,
        "sub": "user-3",
        "aud": "client-test",
        "exp": now + 3600,
        "iat": now,
        "email": "carol@acme.test",
        "roles": ["workflow-admin"],
    }
    login = client.get("/auth/oidc/test-org/login", follow_redirects=False)
    state = next(
        part.split("=", 1)[1]
        for part in login.headers["location"].split("?", 1)[1].split("&")
        if part.startswith("state=")
    )
    first_code = stub_idp.issue_code(claims)
    first = client.get(
        f"/auth/oidc/test-org/callback?code={first_code}&state={state}",
        follow_redirects=False,
    )
    assert first.status_code == 302

    # Reusing the same ``state`` must fail even with a fresh code, because
    # ``state`` is consumed on first use.
    second_code = stub_idp.issue_code(claims)
    second = client.get(
        f"/auth/oidc/test-org/callback?code={second_code}&state={state}",
        follow_redirects=False,
    )
    assert second.status_code == 401


def test_logout_revokes_session(client, oidc_flow, stub_idp, configured_provider):
    now = int(time.time())
    response = _login_and_callback(
        client,
        oidc_flow,
        stub_idp,
        {
            "iss": stub_idp.issuer,
            "sub": "user-4",
            "aud": "client-test",
            "exp": now + 3600,
            "iat": now,
            "email": "dan@acme.test",
            "roles": ["workflow-reviewer"],
        },
    )
    cookie = response.cookies.get("wf_session")
    assert cookie

    logout = client.post("/auth/logout", cookies={"wf_session": cookie})
    assert logout.status_code == 200

    after = client.get("/workflows", cookies={"wf_session": cookie})
    assert after.status_code == 401, after.text


def test_admin_oidc_secret_round_trip_is_encrypted(client, auth_headers, configured_provider):
    """The GET response must never echo the raw secret."""

    resp = client.get("/admin/sso/oidc", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["client_secret"] == "***"
    assert body["organization_id"] == "test-org"
    # And it must persist encrypted in the DB.
    from sqlalchemy import select

    from apps.api.app.db.models import OidcProvider
    from apps.api.app.db.session import session_scope

    with session_scope() as session:
        row = session.scalars(
            select(OidcProvider).where(OidcProvider.organization_id == "test-org")
        ).first()
        assert row is not None
        assert "__vault__" in (row.client_secret or {})


def test_session_principal_resolution_respects_expiry(engine):
    """Expired sessions must not authenticate even if the cookie matches."""

    from apps.api.app.db.session import get_session_factory
    from apps.api.app.sso import resolve_session_principal
    from apps.api.app.db.models import OidcSession, Organization

    factory = get_session_factory()
    with factory() as session:
        session.add(Organization(id="test-org", name="Test"))
        session.add(
            OidcSession(
                id="oidc_expired",
                organization_id="test-org",
                principal="ghost@acme.test",
                role="member",
                expires_at=datetime.utcnow() - timedelta(minutes=5),
            )
        )
        session.commit()
        result = resolve_session_principal(
            session, cookie_value="oidc_expired", client_ip="127.0.0.1"
        )
        assert result is None
