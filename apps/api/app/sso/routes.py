"""HTTP routes for per-tenant OIDC SSO.

Endpoints (all public; auth happens inside the flow):

- ``GET /auth/oidc/{org}/login`` redirects the browser to the tenant IdP.
- ``GET /auth/oidc/{org}/callback`` consumes the code, mints a session,
  sets the ``wf_session`` cookie, and redirects to the post-login path.
- ``POST /auth/logout`` revokes the current session (requires the cookie).

Admin endpoints to manage the per-org provider config live in
:mod:`apps.api.app.sso.admin` to keep the auth-required gating cleanly
separated from the bootstrap-time login path.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.auth import ensure_organization
from apps.api.app.config import get_settings
from apps.api.app.db.models import OidcProvider, OidcSession
from apps.api.app.dependencies import get_db_session
from apps.api.app.security.secrets_vault import get_secrets_vault
from apps.api.app.sso.oidc import (
    OidcError,
    OidcFlow,
    OidcProviderConfig,
    map_oidc_claims_to_role,
)

logger = logging.getLogger(__name__)

# The SSO endpoints are intentionally public: an unauthenticated user must
# be able to start a login or hit a callback. The downstream session/cookie
# is what proves identity to the rest of the API.
router = APIRouter(prefix="/auth", tags=["sso"])

_flow_singleton: OidcFlow | None = None


def get_oidc_flow() -> OidcFlow:
    global _flow_singleton
    if _flow_singleton is None:
        settings = get_settings()
        base = settings.oidc_callback_base_url or settings.web_origin
        _flow_singleton = OidcFlow(
            callback_base_url=base,
            session_lifetime_seconds=settings.oidc_session_lifetime_seconds,
            state_lifetime_seconds=settings.oidc_state_lifetime_seconds,
            discovery_cache_seconds=settings.oidc_discovery_cache_seconds,
        )
    return _flow_singleton


def reset_oidc_flow() -> None:
    """Used by tests to swap in a stub-backed flow."""

    global _flow_singleton
    _flow_singleton = None


def set_oidc_flow(flow: OidcFlow) -> None:
    """Used by tests to install a flow that wraps a stub httpx client."""

    global _flow_singleton
    _flow_singleton = flow


def _load_provider_config(session: Session, organization_id: str) -> OidcProviderConfig:
    stmt = select(OidcProvider).where(
        OidcProvider.organization_id == organization_id,
        OidcProvider.enabled.is_(True),
    )
    row = session.scalars(stmt).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "oidc_not_configured", "message": "No OIDC provider for org"},
        )
    vault = get_secrets_vault()
    decrypted = vault.decrypt(row.client_secret) if row.client_secret else {}
    return OidcProviderConfig(
        organization_id=row.organization_id,
        issuer=row.issuer,
        client_id=row.client_id,
        client_secret=str(decrypted.get("secret", "")),
        audience=row.audience,
        scopes=row.scopes,
        email_claim=row.email_claim,
        role_claim=row.role_claim,
        role_mapping=row.role_mapping or {},
        default_role=row.default_role,
        jit_provision=bool(row.jit_provision),
    )


@router.get("/oidc/{org}/login")
def oidc_login(
    org: str,
    request: Request,
    redirect: str = Query(default="/"),
    session: Session = Depends(get_db_session),
) -> RedirectResponse:
    settings = get_settings()
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC disabled")
    provider = _load_provider_config(session, org)
    flow = get_oidc_flow()
    try:
        url = flow.build_login_url(provider, redirect_path=redirect)
    except OidcError as exc:
        logger.warning("oidc.login.failed org=%s reason=%s", org, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "oidc_discovery_failed", "message": "Unable to start SSO"},
        )
    return RedirectResponse(url, status_code=status.HTTP_302_FOUND)


@router.get("/oidc/{org}/callback")
def oidc_callback(
    org: str,
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    session: Session = Depends(get_db_session),
) -> RedirectResponse:
    settings = get_settings()
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC disabled")

    provider = _load_provider_config(session, org)
    flow = get_oidc_flow()
    try:
        flow.consume_state(state, organization_id=org)
        tokens = flow.exchange_code(provider, code)
    except OidcError as exc:
        logger.warning("oidc.callback.failed org=%s reason=%s", org, exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "oidc_token_invalid", "message": "SSO callback rejected"},
        )

    claims = tokens.claims
    email = claims.get(provider.email_claim) or claims.get("email")
    try:
        role = map_oidc_claims_to_role(
            claims,
            role_claim=provider.role_claim,
            mapping=provider.role_mapping,
            default_role=provider.default_role,
        )
    except OidcError as exc:
        logger.warning("oidc.role.denied org=%s reason=%s", org, exc)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "oidc_role_unmapped", "message": "User has no platform role"},
        )

    ensure_organization(session, org)
    session_id = flow.new_session_id()
    now = datetime.utcnow()
    record = OidcSession(
        id=session_id,
        organization_id=org,
        principal=str(email or claims.get("sub", "oidc-user")),
        email=str(email) if email else None,
        role=role,
        expires_at=now + timedelta(seconds=settings.oidc_session_lifetime_seconds),
        ip=(request.client.host if request.client else None),
        user_agent=request.headers.get("user-agent"),
    )
    session.add(record)
    session.flush()

    redirect_to = settings.oidc_post_login_redirect or "/"
    response = RedirectResponse(redirect_to, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        key=settings.oidc_session_cookie_name,
        value=session_id,
        max_age=settings.oidc_session_lifetime_seconds,
        httponly=True,
        secure=settings.app_env not in {"local", "test"},
        samesite="lax",
        path="/",
    )
    return response


@router.post("/logout")
def oidc_logout(
    request: Request,
    session: Session = Depends(get_db_session),
    wf_session: Annotated[str | None, Cookie()] = None,
) -> dict[str, str]:
    settings = get_settings()
    if wf_session:
        row = session.get(OidcSession, wf_session)
        if row and row.revoked_at is None:
            row.revoked_at = datetime.utcnow()
            session.flush()
    response_payload = {"status": "logged_out"}
    # Caller may want to wipe the cookie client-side as well; we surface
    # the same status code FastAPI does for JSON responses.
    return response_payload


__all__ = ["router", "get_oidc_flow", "reset_oidc_flow", "set_oidc_flow"]
