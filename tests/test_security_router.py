"""Regression tests for the secure-by-default router factory.

The platform contract is: every registered route requires authentication
unless its path is in ``PUBLIC_PATHS``. This test exercises the contract by
iterating the app's route table and hitting each one without a bearer
token; the only acceptable success responses are for the public allowlist.
"""

from __future__ import annotations

from fastapi.routing import APIRoute

from apps.api.app.security.router import PUBLIC_PATHS


def _example_path(template: str) -> str:
    """Replace path parameters with deterministic stub values."""

    out = template
    for token in ("{run_id}", "{source_id}", "{org}", "{id}"):
        out = out.replace(token, "x")
    return out


def test_only_public_paths_answer_without_auth(client):
    """No route outside the allowlist may answer 200 without auth."""

    from apps.api.app.main import app

    failures: list[tuple[str, str, int]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = _example_path(route.path)
        for method in sorted(route.methods or []):
            if method in {"HEAD", "OPTIONS"}:
                continue
            resp = client.request(method, path)
            is_public = route.path in PUBLIC_PATHS
            if is_public:
                # Public endpoints must succeed (or at least not gate on auth).
                if resp.status_code in {401, 403}:
                    failures.append((method, path, resp.status_code))
            else:
                # Protected endpoints must refuse unauthenticated calls.
                if resp.status_code not in {401, 403}:
                    failures.append((method, path, resp.status_code))
    assert not failures, f"Auth contract violations: {failures}"


def test_public_paths_are_documented():
    """If a contributor flips a route to public, the allowlist must say so."""

    from apps.api.app.main import app

    public_routes = [
        route.path
        for route in app.routes
        if isinstance(route, APIRoute) and not (route.dependencies or route.dependant.dependencies)
    ]
    # Every route in the app is registered through a secure router, so the
    # route-level dependency list should be empty. Authentication lives on
    # the router. The allowlist itself is the source of truth.
    for path in public_routes:
        assert path in PUBLIC_PATHS, f"Unexpected public route registered: {path}"


def test_health_endpoint_is_public(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_prometheus_endpoint_is_public(client):
    resp = client.get("/metrics/prometheus")
    assert resp.status_code == 200
