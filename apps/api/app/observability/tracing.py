"""OpenTelemetry-friendly tracing helpers with a no-op fallback."""

from __future__ import annotations

import functools
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger(__name__)


_tracer: Any = None


def setup_tracing(service_name: str = "workflow-platform") -> Any:
    """Initialize OpenTelemetry if available; return tracer or a no-op shim."""

    global _tracer
    try:
        from opentelemetry import trace  # type: ignore
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource  # type: ignore
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore
        from opentelemetry.sdk.trace.export import (  # type: ignore
            BatchSpanProcessor,
            ConsoleSpanExporter,
        )

        provider = TracerProvider(resource=Resource(attributes={SERVICE_NAME: service_name}))
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer(service_name)
        return _tracer
    except Exception:
        _tracer = _NoopTracer()
        return _tracer


class _NoopSpan:
    def set_attribute(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def record_exception(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def end(self) -> None:
        return None


class _NoopTracer:
    @contextmanager
    def start_as_current_span(self, name: str, **_kwargs: Any) -> Iterator[_NoopSpan]:
        span = _NoopSpan()
        start = time.monotonic()
        try:
            yield span
        finally:
            duration = time.monotonic() - start
            logger.debug("span", extra={"span": name, "duration_ms": int(duration * 1000)})


def _get_tracer() -> Any:
    if _tracer is None:
        return _NoopTracer()
    return _tracer


@contextmanager
def traced(name: str, **attributes: Any) -> Iterator[Any]:
    tracer = _get_tracer()
    with tracer.start_as_current_span(name) as span:
        for key, value in attributes.items():
            try:
                span.set_attribute(key, value)
            except Exception:
                pass
        try:
            yield span
        except Exception as exc:
            try:
                span.record_exception(exc)
            except Exception:
                pass
            raise


def traced_fn(name: str | None = None) -> Callable:
    def decorator(fn: Callable) -> Callable:
        span_name = name or fn.__qualname__

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with traced(span_name):
                return fn(*args, **kwargs)

        return wrapper

    return decorator


__all__ = ["setup_tracing", "traced", "traced_fn"]
