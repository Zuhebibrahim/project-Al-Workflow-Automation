"""Connector / outbound security helpers.

This module contains the SSRF guard, secrets vault adapter, and idempotency
replay tracker used by connector implementations and by the workflow
service. Everything is intentionally dependency-free at the top level so
connector authors can call ``check_url`` without pulling in the API package.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from apps.api.app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class SsrfBlockedError(ValueError):
    """Raised when an outbound URL fails the SSRF allowlist."""


_BLOCKED_HOSTNAME_LITERALS = frozenset(
    {
        "localhost",
        "metadata.google.internal",
    }
)


def _is_private_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


@dataclass
class OutboundUrlPolicy:
    """Enforces TLS + private-network blocking for outbound webhook URLs."""

    allow_http: bool = False
    allowlist_hosts: tuple[str, ...] = ()
    block_private_networks: bool = True

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        tenant_allowlist: Iterable[str] = (),
    ) -> OutboundUrlPolicy:
        s = settings or get_settings()
        hosts = tuple(set(list(s.connector_url_allowlist) + list(tenant_allowlist)))
        return cls(
            allow_http=False,
            allowlist_hosts=hosts,
            block_private_networks=s.connector_block_private_networks,
        )

    def check_url(self, url: str) -> None:
        if not isinstance(url, str) or not url:
            raise SsrfBlockedError("url is required")
        parsed = urlparse(url)
        if parsed.scheme.lower() not in {"https"} and not (
            self.allow_http and parsed.scheme.lower() == "http"
        ):
            raise SsrfBlockedError("only https URLs are permitted")
        host = parsed.hostname or ""
        if not host:
            raise SsrfBlockedError("url is missing a hostname")
        host_lower = host.lower()
        if host_lower in _BLOCKED_HOSTNAME_LITERALS:
            raise SsrfBlockedError(f"hostname {host_lower!r} is not permitted")
        if self.allowlist_hosts and not any(
            host_lower == allowed or host_lower.endswith("." + allowed)
            for allowed in self.allowlist_hosts
        ):
            raise SsrfBlockedError(
                f"hostname {host_lower!r} is not in the connector allowlist"
            )
        if self.block_private_networks:
            if _is_private_ip(host_lower):
                raise SsrfBlockedError("private/loopback IP literals are blocked")
            # Resolve and check every returned address; an attacker who controls
            # DNS could otherwise return a public IP at validation time and a
            # private one at fetch time. We still validate at request time.
            try:
                infos = socket.getaddrinfo(host_lower, None)
            except socket.gaierror:
                raise SsrfBlockedError(f"could not resolve hostname {host_lower!r}")
            for info in infos:
                addr = info[4][0]
                if _is_private_ip(addr):
                    raise SsrfBlockedError(
                        f"hostname {host_lower!r} resolves to a private network address"
                    )


# ---------------------------------------------------------------------------
# Idempotency replay
# ---------------------------------------------------------------------------


class _IdempotencyStore:
    """Process-local replay cache for tool calls."""

    def __init__(self, ttl_seconds: int = 3600) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[float, dict[str, Any]]] = {}
        self._ttl = ttl_seconds

    def _gc(self) -> None:
        now = time.time()
        for key in [k for k, (ts, _) in self._items.items() if ts + self._ttl < now]:
            self._items.pop(key, None)

    def lookup(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            self._gc()
            entry = self._items.get(key)
            return entry[1] if entry else None

    def store(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._items[key] = (time.time(), value)


_idempotency_store = _IdempotencyStore()


def idempotency_key(
    *,
    organization_id: str,
    tool_name: str,
    request_id: str,
) -> str:
    return f"{organization_id}:{tool_name}:{request_id}"


def find_prior_result(
    *,
    organization_id: str,
    tool_name: str,
    request_id: str,
) -> dict[str, Any] | None:
    return _idempotency_store.lookup(
        idempotency_key(
            organization_id=organization_id,
            tool_name=tool_name,
            request_id=request_id,
        )
    )


def record_result(
    *,
    organization_id: str,
    tool_name: str,
    request_id: str,
    payload: dict[str, Any],
) -> None:
    _idempotency_store.store(
        idempotency_key(
            organization_id=organization_id,
            tool_name=tool_name,
            request_id=request_id,
        ),
        payload,
    )


def reset_idempotency_store() -> None:
    """Used by tests."""

    global _idempotency_store
    _idempotency_store = _IdempotencyStore()


# ---------------------------------------------------------------------------
# Connector quota + circuit breaker
# ---------------------------------------------------------------------------


@dataclass
class CircuitState:
    failures: deque[float]
    opened_until: float = 0.0


class ConnectorCircuitBreaker:
    """Auto-disable a connector for an org after sustained failures."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._states: dict[tuple[str, str], CircuitState] = defaultdict(
            lambda: CircuitState(failures=deque(maxlen=64))
        )
        self._lock = threading.Lock()

    def is_open(self, organization_id: str, connector: str) -> bool:
        with self._lock:
            state = self._states[(organization_id, connector)]
            return state.opened_until > time.time()

    def record_failure(self, organization_id: str, connector: str) -> bool:
        """Record a failure and return True if the breaker just opened."""

        now = time.time()
        window = self._settings.connector_breaker_window_seconds
        threshold = self._settings.connector_breaker_error_threshold
        with self._lock:
            state = self._states[(organization_id, connector)]
            state.failures.append(now)
            # Drop expired failures.
            while state.failures and state.failures[0] + window < now:
                state.failures.popleft()
            if len(state.failures) >= threshold and state.opened_until < now:
                state.opened_until = now + window
                logger.warning(
                    "Connector circuit opened: org=%s connector=%s failures=%d",
                    organization_id,
                    connector,
                    len(state.failures),
                )
                return True
        return False

    def record_success(self, organization_id: str, connector: str) -> None:
        with self._lock:
            state = self._states[(organization_id, connector)]
            state.failures.clear()
            state.opened_until = 0.0


_breaker: ConnectorCircuitBreaker | None = None


def get_circuit_breaker() -> ConnectorCircuitBreaker:
    global _breaker
    if _breaker is None:
        _breaker = ConnectorCircuitBreaker()
    return _breaker


def reset_circuit_breaker() -> None:
    global _breaker
    _breaker = None


__all__ = [
    "ConnectorCircuitBreaker",
    "OutboundUrlPolicy",
    "SsrfBlockedError",
    "find_prior_result",
    "get_circuit_breaker",
    "idempotency_key",
    "record_result",
    "reset_circuit_breaker",
    "reset_idempotency_store",
]
