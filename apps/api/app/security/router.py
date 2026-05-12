"""Secure-by-default APIRouter factory.

Every router produced by :func:`make_secure_router` requires the caller to
present a valid principal unless ``public=True`` is set. Future routes that
forget to add a `principal: Principal = Depends(get_principal)` argument
still inherit the auth dependency from the router, so the platform fails
closed instead of open.

Usage::

    router = make_secure_router(prefix="/workflows", tags=["workflows"])

    @router.get("")
    def list_workflows(principal: Principal = Depends(get_principal), ...):
        ...

For role-restricted route groups::

    admin_router = make_secure_router(prefix="/admin", require_role="admin")

The opt-out is intentionally noisy::

    public_router = make_secure_router(prefix="/health", public=True)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from apps.api.app.auth import get_principal, require_roles

# Allowlist of public paths. The regression test in
# ``tests/test_security_router.py`` asserts no other route answers 200
# without an Authorization header.
#
# SSO endpoints are public by necessity (an unauthenticated browser must
# be able to start the login flow). The session cookie minted by the
# callback is what then proves identity to the rest of the API.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/metrics/prometheus",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/auth/oidc/{org}/login",
        "/auth/oidc/{org}/callback",
        "/auth/logout",
    }
)


def make_secure_router(
    *,
    require_role: str | None = None,
    public: bool = False,
    **kwargs: Any,
) -> APIRouter:
    """Return an APIRouter that requires auth unless explicitly public.

    Args:
        require_role: optional role gate. When set, every route requires the
            caller to satisfy ``require_roles(require_role)`` in addition to
            being authenticated.
        public: opt out of authentication for the entire router. Use only
            for health / metrics endpoints. The test suite enforces that
            no other path is public.
        **kwargs: passed through to ``APIRouter`` (``prefix``, ``tags``,
            ``responses``, etc).
    """

    dependencies = list(kwargs.pop("dependencies", []) or [])
    if not public:
        if require_role:
            dependencies.append(Depends(require_roles(require_role)))
        else:
            dependencies.append(Depends(get_principal))
    return APIRouter(dependencies=dependencies, **kwargs)


__all__ = ["PUBLIC_PATHS", "make_secure_router"]
