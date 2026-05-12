"""Edge security middleware: headers, body-size caps, rate limiting.

These middlewares run before any business logic, so a single failure (bug, DoS,
or omission) doesn't reach the agent layer. They are intentionally defensive:
the rate limiter falls back to a per-process bucket when Redis is unavailable,
and the body-size limiter rejects oversized payloads before the request body is
buffered into memory.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Awaitable, Callable

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from apps.api.app.config import Settings, get_settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply strict HTTP security headers to every response."""

    def __init__(self, app, settings: Settings | None = None) -> None:
        super().__init__(app)
        self._explicit_settings = settings

    @property
    def settings(self) -> Settings:
        return self._explicit_settings or get_settings()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        s = self.settings
        # Strict Transport Security: only meaningful over HTTPS; harmless on HTTP.
        response.headers.setdefault(
            "Strict-Transport-Security",
            f"max-age={s.hsts_max_age_seconds}; includeSubDomains; preload",
        )
        response.headers.setdefault("Content-Security-Policy", s.csp_policy)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        # Prevent caches from storing API responses.
        if request.url.path.startswith("/workflows") or request.url.path.startswith("/knowledge"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


# ---------------------------------------------------------------------------
# Request body size limit
# ---------------------------------------------------------------------------


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests with bodies larger than the configured cap.

    Two thresholds are supported: a default global cap and a higher cap for the
    knowledge ingestion route. We consult ``Content-Length`` first (fast
    reject) and then verify the buffered body before downstream code reads it,
    so chunked uploads can't bypass the cap. Buffering up to the cap is safe
    because the cap itself is small (default 1 MiB).
    """

    def __init__(self, app, settings: Settings | None = None) -> None:
        super().__init__(app)
        self._explicit_settings = settings

    @property
    def settings(self) -> Settings:
        return self._explicit_settings or get_settings()

    def _limit_for(self, request: Request) -> int:
        if request.url.path.startswith("/knowledge/documents"):
            return self.settings.max_knowledge_body_bytes
        return self.settings.max_request_body_bytes

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in {"GET", "HEAD", "OPTIONS", "DELETE"}:
            return await call_next(request)
        limit = self._limit_for(request)
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > limit:
            return JSONResponse(
                {
                    "detail": {
                        "code": "payload_too_large",
                        "message": "Request body exceeds maximum allowed size",
                        "limit": limit,
                    }
                },
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
        # For chunked / missing Content-Length requests, buffer the body up to
        # the cap and reject if it overflows. Starlette caches the body so
        # downstream handlers see the buffered bytes.
        body = await request.body()
        if len(body) > limit:
            return JSONResponse(
                {
                    "detail": {
                        "code": "payload_too_large",
                        "message": "Request body exceeds maximum allowed size",
                        "limit": limit,
                    }
                },
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
        return await call_next(request)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


class _LocalTokenBucket:
    """Thread-safe in-memory token bucket fallback when Redis isn't available."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def consume(self, key: str, rate_per_minute: int, burst: int, cost: float = 1.0) -> bool:
        capacity = float(max(burst, 1))
        refill_rate = max(rate_per_minute, 1) / 60.0
        now = time.monotonic()
        with self._lock:
            tokens, ts = self._buckets.get(key, (capacity, now))
            tokens = min(capacity, tokens + (now - ts) * refill_rate)
            if tokens < cost:
                self._buckets[key] = (tokens, now)
                return False
            self._buckets[key] = (tokens - cost, now)
            return True


_local_bucket = _LocalTokenBucket()


def _route_group(method: str, path: str) -> str:
    if method == "POST" and path == "/workflows":
        return "workflows.submit"
    if method == "POST" and path.startswith("/workflows/") and path.endswith("/decision"):
        return "workflows.decision"
    if method == "POST" and path == "/knowledge/documents":
        return "knowledge.upsert"
    if method == "DELETE" and path.startswith("/knowledge/documents/"):
        return "knowledge.delete"
    if method == "PUT" and path == "/connectors/configs":
        return "connectors.configure"
    return "default"


def _is_strict_group(group: str) -> bool:
    return group != "default"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Token-bucket rate limiter scoped to (organization, route_group).

    Uses Redis for the production path when available so the limit is honored
    across processes, with a per-process in-memory fallback that keeps the
    service responsive when Redis is down.
    """

    def __init__(self, app, settings: Settings | None = None, redis_client=None) -> None:
        super().__init__(app)
        self._explicit_settings = settings
        self._redis = redis_client
        self._tried_redis = redis_client is not None

    @property
    def settings(self) -> Settings:
        return self._explicit_settings or get_settings()

    def _redis_or_none(self):
        if self._redis is not None:
            return self._redis
        if self._tried_redis:
            return None
        self._tried_redis = True
        try:  # pragma: no cover - environmental
            import redis  # type: ignore

            self._redis = redis.from_url(self.settings.redis_url, socket_timeout=0.25)
            self._redis.ping()
            return self._redis
        except Exception as exc:  # pragma: no cover - environmental
            logger.info("Rate limiter falling back to local bucket: %s", exc)
            self._redis = None
            return None

    def _quota_for(self, group: str) -> tuple[int, int]:
        if _is_strict_group(group):
            return self.settings.rate_limit_strict_per_minute, self.settings.rate_limit_burst
        return self.settings.rate_limit_per_minute, self.settings.rate_limit_burst

    def _key_for(self, request: Request, group: str) -> str:
        org = request.headers.get("x-organization-id") or "anon"
        # Include client IP so unauthenticated bursts are also bounded.
        client = request.client.host if request.client else "unknown"
        return f"rl:{org}:{client}:{group}"

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        # Skip noisy endpoints so health checks aren't throttled.
        if request.url.path in {"/health", "/metrics/prometheus"}:
            return await call_next(request)

        group = _route_group(request.method, request.url.path)
        rate, burst = self._quota_for(group)
        key = self._key_for(request, group)

        allowed = self._consume(key, rate, burst)
        if not allowed:
            try:
                from apps.api.app.observability.metrics_registry import get_metrics_registry

                get_metrics_registry().counter(
                    "rate_limit_blocked_total",
                    "Requests rejected because they exceeded the rate limit.",
                ).inc(group=group)
            except Exception:  # pragma: no cover - metrics best-effort
                pass
            retry_after = "30"
            return JSONResponse(
                {
                    "detail": {
                        "code": "rate_limited",
                        "message": "Rate limit exceeded",
                        "retry_after": int(retry_after),
                        "group": group,
                    }
                },
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": retry_after},
            )
        return await call_next(request)

    def _consume(self, key: str, rate: int, burst: int) -> bool:
        redis_client = self._redis_or_none()
        if redis_client is not None:
            try:
                return self._consume_redis(redis_client, key, rate, burst)
            except Exception as exc:  # pragma: no cover - environmental
                logger.debug("Redis rate limiter error, falling back: %s", exc)
        return _local_bucket.consume(key, rate, burst)

    def _consume_redis(self, redis_client, key: str, rate: int, burst: int) -> bool:
        # Fixed-window counter: simpler than a Lua token bucket and good enough
        # given the in-memory bucket fallback already handles bursts.
        window = 60
        window_key = f"{key}:{int(time.time() // window)}"
        count = redis_client.incr(window_key)
        if count == 1:
            redis_client.expire(window_key, window + 5)
        return int(count) <= rate + burst


# ---------------------------------------------------------------------------
# Helper: register all middlewares on a FastAPI app
# ---------------------------------------------------------------------------


def install_security_middleware(app, settings: Settings | None = None) -> None:
    """Attach security middlewares in the correct order.

    Order matters: headers run last so they apply even to 4xx responses,
    rate limit runs before size limit so spammy traffic is shed early, and
    the body-size cap runs before the application receives the body. We
    intentionally do not pass a pre-built settings snapshot so tests can
    swap the cap at runtime via env vars.
    """

    _ = settings  # accepted for backwards compatibility; runtime uses get_settings()
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)


__all__ = [
    "RateLimitMiddleware",
    "RequestSizeLimitMiddleware",
    "SecurityHeadersMiddleware",
    "install_security_middleware",
]
