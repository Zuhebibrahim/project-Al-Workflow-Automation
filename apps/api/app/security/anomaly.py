"""Runtime anomaly detectors.

These are intentionally lightweight, single-process detectors that augment
Prometheus alerts (which run out-of-band). They emit ``WARNING`` logs and
increment counters so operators can wire them into PagerDuty / Slack.

The three detectors mirror the plan:

- :class:`AuthFailureBurstDetector` — failed-auth burst from a single IP.
  Already populated by :mod:`apps.api.app.auth`; this module exposes a
  read-only query helper for tests / dashboards.
- :class:`LlmCostSpikeDetector` — rolling-window USD spend across the
  whole platform; fires when the spend exceeds a configured threshold.
- The connector circuit breaker is implemented in
  :mod:`packages.connectors.security`; we re-export it here for symmetry.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass

from apps.api.app.config import Settings, get_settings
from packages.connectors.security import ConnectorCircuitBreaker, get_circuit_breaker

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Auth failure burst (query helper; recording is done in auth.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuthBurstSnapshot:
    ip: str
    count: int
    window_seconds: int


class AuthFailureBurstDetector:
    """Read-only view of the recent auth-failure ring buffer."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def snapshot(self, ip: str) -> AuthBurstSnapshot:
        from apps.api.app.auth import _AUTH_FAILURE_HISTORY, _AUTH_FAILURE_LOCK

        window = self._settings.auth_failure_burst_window_seconds
        cutoff = time.time() - window
        with _AUTH_FAILURE_LOCK:
            count = sum(1 for ts, src in _AUTH_FAILURE_HISTORY if ts >= cutoff and src == ip)
        return AuthBurstSnapshot(ip=ip, count=count, window_seconds=window)

    def is_bursting(self, ip: str) -> bool:
        snap = self.snapshot(ip)
        return snap.count >= self._settings.auth_failure_burst_threshold


# ---------------------------------------------------------------------------
# LLM cost spike
# ---------------------------------------------------------------------------


class LlmCostSpikeDetector:
    """Track USD spend in a sliding window and alert on spikes.

    A simple ring buffer of (timestamp, usd) entries. Anything older than the
    window is discarded on each query, so the detector stays bounded.
    """

    def __init__(
        self,
        *,
        window_seconds: int = 300,
        threshold_usd: float = 5.0,
    ) -> None:
        self.window_seconds = window_seconds
        self.threshold_usd = threshold_usd
        self._lock = threading.Lock()
        self._events: deque[tuple[float, float]] = deque(maxlen=4096)
        self._already_alerted_until: float = 0.0

    def record(self, usd: float) -> bool:
        """Record a charge and return True if a spike alert just fired."""

        if usd <= 0:
            return False
        now = time.time()
        with self._lock:
            self._events.append((now, usd))
            self._trim(now)
            total = sum(value for _, value in self._events)
            if total >= self.threshold_usd and self._already_alerted_until < now:
                self._already_alerted_until = now + self.window_seconds
                logger.warning(
                    "llm.cost.spike total_usd=%.4f window=%ds threshold=%.4f",
                    total,
                    self.window_seconds,
                    self.threshold_usd,
                )
                try:
                    from apps.api.app.observability.metrics_registry import get_metrics_registry

                    get_metrics_registry().counter(
                        "llm_cost_spike_total",
                        "Detected rolling-window LLM cost spikes.",
                    ).inc()
                except Exception:  # pragma: no cover - metrics best-effort
                    pass
                return True
        return False

    def current_spend(self) -> float:
        now = time.time()
        with self._lock:
            self._trim(now)
            return sum(value for _, value in self._events)

    def _trim(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()


_cost_detector: LlmCostSpikeDetector | None = None


def get_cost_spike_detector() -> LlmCostSpikeDetector:
    global _cost_detector
    if _cost_detector is None:
        _cost_detector = LlmCostSpikeDetector()
    return _cost_detector


def reset_cost_spike_detector() -> None:
    global _cost_detector
    _cost_detector = None


__all__ = [
    "AuthBurstSnapshot",
    "AuthFailureBurstDetector",
    "ConnectorCircuitBreaker",
    "LlmCostSpikeDetector",
    "get_circuit_breaker",
    "get_cost_spike_detector",
    "reset_cost_spike_detector",
]
