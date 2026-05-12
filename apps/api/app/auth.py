"""Authentication, tenant context, and role checks for the API."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from threading import Lock

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.config import get_settings
from apps.api.app.db.models import ApiKey, AuditEvent, Organization
from apps.api.app.dependencies import get_db_session

logger = logging.getLogger(__name__)

# Default dev tokens that must never be accepted in production-like envs.
_FORBIDDEN_PROD_DEV_TOKENS = frozenset({"demo-token", "dev-token", "auth_dev_token", ""})

# Burst detector: in-process ring buffer of (timestamp, ip).
_AUTH_FAILURE_HISTORY: deque[tuple[float, str]] = deque(maxlen=2048)
_AUTH_FAILURE_LOCK = Lock()

ROLE_HIERARCHY: dict[str, int] = {
    "viewer": 1,
    "member": 2,
    "reviewer": 3,
    "admin": 4,
}


@dataclass(frozen=True)
class Principal:
    """The authenticated caller's identity and tenant."""

    organization_id: str
    role: str
    principal: str
    api_key_id: str | None = None

    def has_role(self, required: str) -> bool:
        return ROLE_HIERARCHY.get(self.role, 0) >= ROLE_HIERARCHY.get(required, 0)


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_key() -> str:
    return f"wp_{secrets.token_urlsafe(28)}"


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


def _token_prefix(raw_token: str) -> str:
    """Return a short, non-reversible fingerprint suitable for audit logs."""

    if not raw_token:
        return "<empty>"
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()[:12]


def _record_auth_failure(
    session: Session | None,
    reason: str,
    *,
    raw_token: str | None,
    org_header: str | None,
    client_ip: str | None,
) -> None:
    fingerprint = _token_prefix(raw_token or "")
    ip = client_ip or "unknown"
    now = time.time()
    with _AUTH_FAILURE_LOCK:
        _AUTH_FAILURE_HISTORY.append((now, ip))

    # Audit writes must survive the HTTPException unwind. The request-scoped
    # session in ``get_db_session`` gets rolled back when authenticate raises,
    # so we open a dedicated short-lived session and commit it here.
    try:
        from apps.api.app.db.session import get_session_factory

        factory = get_session_factory()
        with factory() as audit_session:
            audit_session.add(
                AuditEvent(
                    organization_id=(org_header or "unknown"),
                    actor="anonymous",
                    action="auth.failed",
                    target_id=None,
                    target_type="auth",
                    metadata_json={
                        "reason": reason,
                        "token_fingerprint": fingerprint,
                        "client_ip": ip,
                    },
                )
            )
            audit_session.commit()
    except Exception as exc:  # pragma: no cover - audit best-effort
        logger.warning("Failed to write auth.failed audit event: %s", exc)

    try:
        from apps.api.app.observability.metrics_registry import get_metrics_registry

        get_metrics_registry().counter(
            "auth_failures_total",
            "Authentication failures by reason.",
        ).inc(reason=reason)
    except Exception:  # pragma: no cover - metrics best-effort
        pass

    _maybe_emit_burst_alert(reason=reason, ip=ip)


def _maybe_emit_burst_alert(*, reason: str, ip: str) -> None:
    settings = get_settings()
    window = settings.auth_failure_burst_window_seconds
    threshold = settings.auth_failure_burst_threshold
    cutoff = time.time() - window
    with _AUTH_FAILURE_LOCK:
        recent = [item for item in _AUTH_FAILURE_HISTORY if item[0] >= cutoff and item[1] == ip]
    if len(recent) >= threshold:
        logger.warning(
            "auth.failure.burst ip=%s window=%ss count=%d reason=%s",
            ip,
            window,
            len(recent),
            reason,
        )
        try:
            from apps.api.app.observability.metrics_registry import get_metrics_registry

            get_metrics_registry().counter(
                "auth_failure_burst_total",
                "Detected bursts of authentication failures from a single IP.",
            ).inc(ip=ip)
        except Exception:  # pragma: no cover - metrics best-effort
            pass


def authenticate(
    session: Session,
    raw_token: str | None,
    org_header: str | None = None,
    *,
    client_ip: str | None = None,
) -> Principal:
    settings = get_settings()
    if not settings.auth_enabled:
        return Principal(
            organization_id=org_header or settings.auth_default_org,
            role=settings.auth_default_role,
            principal="anonymous",
        )

    if not raw_token:
        _record_auth_failure(
            session,
            reason="missing_bearer",
            raw_token=None,
            org_header=org_header,
            client_ip=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header (expected 'Bearer <token>')",
        )

    dev_env = settings.app_env in {"local", "test", "dev"}
    dev_token = settings.auth_dev_token or ""
    # Hard fence: never accept a default dev token outside local/test envs, even
    # if AUTH_DEV_TOKEN happens to match it.
    if dev_env and dev_token and hmac.compare_digest(raw_token, dev_token):
        if settings.is_production or dev_token in _FORBIDDEN_PROD_DEV_TOKENS and not dev_env:
            _record_auth_failure(
                session,
                reason="dev_token_blocked",
                raw_token=raw_token,
                org_header=org_header,
                client_ip=client_ip,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Dev token not allowed in this environment",
            )
        return Principal(
            organization_id=org_header or settings.auth_default_org,
            role=settings.auth_default_role,
            principal="dev-token",
        )

    key_hash = hash_api_key(raw_token)
    stmt = select(ApiKey).where(ApiKey.revoked.is_(False))
    candidates = session.scalars(stmt).all()
    api_key: ApiKey | None = None
    for candidate in candidates:
        if hmac.compare_digest(candidate.key_hash, key_hash):
            api_key = candidate
            break
    if not api_key:
        _record_auth_failure(
            session,
            reason="invalid_api_key",
            raw_token=raw_token,
            org_header=org_header,
            client_ip=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key",
        )
    if org_header and not hmac.compare_digest(org_header, api_key.organization_id):
        _record_auth_failure(
            session,
            reason="org_mismatch",
            raw_token=raw_token,
            org_header=org_header,
            client_ip=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API key does not belong to the requested organization",
        )
    return Principal(
        organization_id=api_key.organization_id,
        role=api_key.role,
        principal=api_key.principal,
        api_key_id=api_key.id,
    )


async def get_principal(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    session: Session = Depends(get_db_session),
) -> Principal:
    """Resolve the caller's :class:`Principal` from cookie or bearer token.

    Resolution order:

    1. OIDC session cookie (``wf_session``). If a non-expired, non-revoked
       session row matches, we return its bound principal. The bearer
       token is ignored so a hijacked token can't override a real login.
    2. Bearer token (legacy API keys + dev token).

    If neither succeeds, the bearer path runs first because its error
    message is the more useful one for API clients.
    """

    settings = get_settings()
    cookie_value = request.cookies.get(settings.oidc_session_cookie_name)
    client_ip = request.client.host if request.client else None
    if cookie_value:
        try:
            from apps.api.app.sso import resolve_session_principal

            session_principal = resolve_session_principal(
                session, cookie_value=cookie_value, client_ip=client_ip
            )
        except Exception:  # pragma: no cover - SSO module is best-effort
            session_principal = None
        if session_principal is not None:
            return session_principal
    token = _extract_bearer(authorization)
    return authenticate(session, token, x_organization_id, client_ip=client_ip)


def require_roles(*roles: str):
    """FastAPI dependency factory for role-protected routes."""

    allowed = set(roles)

    async def _checker(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed and not any(principal.has_role(r) for r in roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {sorted(allowed)}",
            )
        return principal

    return _checker


def ensure_organization(session: Session, organization_id: str, name: str | None = None) -> Organization:
    org = session.get(Organization, organization_id)
    if org is None:
        org = Organization(id=organization_id, name=name or organization_id.replace("-", " ").title())
        session.add(org)
        session.flush()
    return org


def issue_api_key(
    session: Session,
    organization_id: str,
    role: str = "member",
    principal: str = "service-account",
    label: str = "default",
) -> tuple[str, ApiKey]:
    raw = generate_api_key()
    record = ApiKey(
        organization_id=organization_id,
        key_hash=hash_api_key(raw),
        role=role,
        principal=principal,
        label=label,
    )
    session.add(record)
    session.flush()
    return raw, record


def filter_to_org(rows: Iterable, organization_id: str):
    return [row for row in rows if getattr(row, "organization_id", None) == organization_id]


__all__ = [
    "Principal",
    "ROLE_HIERARCHY",
    "authenticate",
    "ensure_organization",
    "filter_to_org",
    "generate_api_key",
    "get_principal",
    "hash_api_key",
    "issue_api_key",
    "require_roles",
]
