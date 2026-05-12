"""Admin endpoints to configure per-tenant OIDC providers.

Only callers with the ``admin`` role may upsert or delete provider
configuration. The client secret is encrypted via the secrets vault at
write time and never echoed back on reads (the GET response returns
``{"client_secret": "***"}``).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.auth import Principal, ensure_organization, require_roles
from apps.api.app.db.models import OidcProvider
from apps.api.app.dependencies import get_db_session
from apps.api.app.security.router import make_secure_router
from apps.api.app.security.secrets_vault import get_secrets_vault
from apps.api.app.sso.routes import get_oidc_flow
from fastapi import Depends, HTTPException, status


class OidcProviderIn(BaseModel):
    organization_id: str = Field(..., min_length=1, max_length=64)
    issuer: str
    client_id: str
    client_secret: str
    audience: str | None = None
    scopes: str = "openid email profile"
    email_claim: str = "email"
    role_claim: str | None = "roles"
    role_mapping: dict[str, str] = Field(default_factory=dict)
    default_role: str | None = None
    jit_provision: bool = True
    enabled: bool = True


class OidcProviderOut(BaseModel):
    id: str
    organization_id: str
    issuer: str
    client_id: str
    audience: str | None
    scopes: str
    email_claim: str
    role_claim: str | None
    role_mapping: dict[str, str]
    default_role: str | None
    jit_provision: bool
    enabled: bool
    client_secret: str = "***"


router = make_secure_router(prefix="/admin/sso", tags=["sso-admin"], require_role="admin")


def _to_out(row: OidcProvider) -> OidcProviderOut:
    return OidcProviderOut(
        id=row.id,
        organization_id=row.organization_id,
        issuer=row.issuer,
        client_id=row.client_id,
        audience=row.audience,
        scopes=row.scopes,
        email_claim=row.email_claim,
        role_claim=row.role_claim,
        role_mapping=row.role_mapping or {},
        default_role=row.default_role,
        jit_provision=bool(row.jit_provision),
        enabled=bool(row.enabled),
    )


@router.put("/oidc", response_model=OidcProviderOut)
def upsert_oidc_provider(
    payload: OidcProviderIn,
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> OidcProviderOut:
    if payload.organization_id != principal.organization_id:
        # Cross-tenant writes would be a hard escalation. Block at the edge.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "cross_tenant_oidc_write",
                "message": "Admins can only configure their own org",
            },
        )
    ensure_organization(session, payload.organization_id)
    vault = get_secrets_vault()
    encrypted_secret = vault.encrypt({"secret": payload.client_secret})

    stmt = select(OidcProvider).where(OidcProvider.organization_id == payload.organization_id)
    row = session.scalars(stmt).first()
    if row is None:
        row = OidcProvider(
            organization_id=payload.organization_id,
            issuer=payload.issuer.rstrip("/"),
            client_id=payload.client_id,
            client_secret=encrypted_secret,
            audience=payload.audience,
            scopes=payload.scopes,
            email_claim=payload.email_claim,
            role_claim=payload.role_claim,
            role_mapping=payload.role_mapping,
            default_role=payload.default_role,
            jit_provision=payload.jit_provision,
            enabled=payload.enabled,
        )
        session.add(row)
    else:
        row.issuer = payload.issuer.rstrip("/")
        row.client_id = payload.client_id
        row.client_secret = encrypted_secret
        row.audience = payload.audience
        row.scopes = payload.scopes
        row.email_claim = payload.email_claim
        row.role_claim = payload.role_claim
        row.role_mapping = payload.role_mapping
        row.default_role = payload.default_role
        row.jit_provision = payload.jit_provision
        row.enabled = payload.enabled
        row.updated_at = datetime.utcnow()
    session.flush()
    # Invalidate any cached discovery doc so the next login refetches.
    try:
        get_oidc_flow().invalidate_discovery(row.issuer)
    except Exception:  # pragma: no cover - cache best-effort
        pass
    return _to_out(row)


@router.get("/oidc", response_model=OidcProviderOut | None)
def get_oidc_provider(
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> OidcProviderOut | None:
    stmt = select(OidcProvider).where(OidcProvider.organization_id == principal.organization_id)
    row = session.scalars(stmt).first()
    if not row:
        return None
    return _to_out(row)


__all__ = ["router"]
