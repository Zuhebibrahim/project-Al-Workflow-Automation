"""FastAPI middleware that binds correlation IDs to every request."""

from __future__ import annotations

import time
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from apps.api.app.observability.logging import (
    bind_correlation,
    clear_correlation,
    get_logger,
)

logger = get_logger("api.request")


class CorrelationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        request_id = request.headers.get("X-Request-Id") or str(uuid4())
        clear_correlation()
        bind_correlation(request_id=request_id, path=request.url.path, method=request.method)
        start = time.monotonic()
        try:
            response: Response = await call_next(request)
        except Exception:  # pragma: no cover - defensive
            logger.exception("Unhandled error in request")
            raise
        else:
            duration_ms = int((time.monotonic() - start) * 1000)
            response.headers["X-Request-Id"] = request_id
            logger.info(
                "request",
                extra={"status_code": response.status_code, "duration_ms": duration_ms},
            )
            return response
        finally:
            clear_correlation()
