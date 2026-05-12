"""Per-tenant OIDC SSO: discovery, code exchange, session management."""

from apps.api.app.sso.oidc import (
    OidcDiscoveryDocument,
    OidcError,
    OidcFlow,
    OidcProviderConfig,
    map_oidc_claims_to_role,
)

__all__ = [
    "OidcDiscoveryDocument",
    "OidcError",
    "OidcFlow",
    "OidcProviderConfig",
    "map_oidc_claims_to_role",
]


def resolve_session_principal(session, *, cookie_value: str | None, client_ip: str | None):
    """Resolve a ``wf_session`` cookie to a :class:`Principal` or ``None``.

    The function is here (rather than in ``auth.py``) so the auth module
    does not have a hard import-time dependency on the SSO subsystem;
    ``apps.api.app.auth`` imports this lazily.
    """

    from datetime import datetime

    from apps.api.app.auth import Principal
    from apps.api.app.db.models import OidcSession

    if not cookie_value:
        return None
    row = session.get(OidcSession, cookie_value)
    if not row:
        return None
    if row.revoked_at is not None:
        return None
    if row.expires_at < datetime.utcnow():
        return None
    return Principal(
        organization_id=row.organization_id,
        role=row.role,
        principal=row.principal,
    )
