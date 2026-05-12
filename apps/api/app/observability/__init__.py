"""Observability: structured logging, request IDs, OpenTelemetry hooks, metrics."""

from apps.api.app.observability.logging import (
    bind_correlation,
    clear_correlation,
    configure_logging,
    get_logger,
)
from apps.api.app.observability.tracing import setup_tracing, traced

__all__ = [
    "bind_correlation",
    "clear_correlation",
    "configure_logging",
    "get_logger",
    "setup_tracing",
    "traced",
]
