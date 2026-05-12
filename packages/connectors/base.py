"""Connector base classes shared by all enterprise integrations."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from packages.connectors.security import (
    find_prior_result,
    get_circuit_breaker,
    record_result,
)

logger = logging.getLogger(__name__)


class ConnectorError(Exception):
    """Raised when a connector permanently fails."""


@dataclass
class ConnectorContext:
    organization_id: str
    actor: str
    dry_run: bool = False
    config: dict[str, Any] = field(default_factory=dict)
    idempotency_key: str | None = None


@dataclass
class ConnectorAction:
    name: str
    arguments: dict[str, Any]


@dataclass
class ConnectorResult:
    status: str  # planned | executed | failed | skipped
    summary: str
    response: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0
    duration_ms: int = 0
    error: str | None = None


class Connector(ABC):
    """Base class enforcing the connector lifecycle.

    Concrete connectors implement ``_execute`` for the actual side-effecting
    call. ``run`` adds dry-run handling, attempt counting, retry, and basic
    error capture. Real production connectors should also call out to a
    secrets store rather than reading raw config.
    """

    name: str = "connector"
    max_attempts: int = 3
    requires_approval: bool = True

    def validate(self, action: ConnectorAction) -> None:
        """Override to raise ``ConnectorError`` for invalid arguments."""

    def dry_run(self, action: ConnectorAction) -> str:
        return f"[dry-run] {self.name}.{action.name} args={action.arguments}"

    def run(self, action: ConnectorAction, context: ConnectorContext) -> ConnectorResult:
        try:
            self.validate(action)
        except ConnectorError as exc:
            return ConnectorResult(
                status="failed",
                summary=f"{self.name}.{action.name} validation failed",
                error=str(exc),
            )
        if context.dry_run:
            return ConnectorResult(
                status="planned",
                summary=self.dry_run(action),
                response={"dry_run": True},
            )

        breaker = get_circuit_breaker()
        if breaker.is_open(context.organization_id, self.name):
            return ConnectorResult(
                status="failed",
                summary=f"{self.name} circuit breaker open for {context.organization_id}",
                error="circuit_open",
            )

        request_id = (
            context.idempotency_key
            or str(action.arguments.get("request_id"))
            or f"{self.name}:{int(time.time() * 1000)}"
        )

        prior = find_prior_result(
            organization_id=context.organization_id,
            tool_name=self.name,
            request_id=request_id,
        )
        if prior is not None:
            return ConnectorResult(
                status=prior.get("status", "executed"),
                summary=prior.get("summary", f"{self.name}.{action.name} replayed"),
                response=prior.get("response", {}),
                attempts=int(prior.get("attempts", 1)),
                duration_ms=int(prior.get("duration_ms", 0)),
                error=prior.get("error"),
            )

        start = time.monotonic()
        attempts = 0
        last_error: Exception | None = None
        while attempts < self.max_attempts:
            attempts += 1
            try:
                payload = self._execute(action, context)
                result = ConnectorResult(
                    status="executed",
                    summary=self._summarize(action, payload),
                    response=payload,
                    attempts=attempts,
                    duration_ms=int((time.monotonic() - start) * 1000),
                )
                breaker.record_success(context.organization_id, self.name)
                record_result(
                    organization_id=context.organization_id,
                    tool_name=self.name,
                    request_id=request_id,
                    payload={
                        "status": result.status,
                        "summary": result.summary,
                        "response": result.response,
                        "attempts": result.attempts,
                        "duration_ms": result.duration_ms,
                    },
                )
                return result
            except ConnectorError as exc:
                last_error = exc
                break
            except Exception as exc:  # pragma: no cover - environmental
                last_error = exc
                logger.warning(
                    "Connector %s attempt %d failed: %s",
                    self.name,
                    attempts,
                    exc,
                )
                time.sleep(min(2 ** attempts, 5))

        breaker.record_failure(context.organization_id, self.name)
        return ConnectorResult(
            status="failed",
            summary=f"{self.name}.{action.name} failed after {attempts} attempts",
            attempts=attempts,
            duration_ms=int((time.monotonic() - start) * 1000),
            error=str(last_error) if last_error else None,
        )

    @abstractmethod
    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        """Perform the side-effecting call and return a serializable response."""

    def _summarize(self, action: ConnectorAction, response: dict[str, Any]) -> str:
        return f"{self.name}.{action.name} executed"


__all__ = [
    "Connector",
    "ConnectorAction",
    "ConnectorContext",
    "ConnectorError",
    "ConnectorResult",
]
