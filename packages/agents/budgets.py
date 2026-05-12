"""Per-tenant LLM token and cost budgets.

Uses Redis when available so the budget is shared across processes and the
worker. Falls back to per-process counters so unit tests and local dev still
hit the budget code path. Budgets are tracked per UTC day.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from apps.api.app.config import Settings, get_settings

logger = logging.getLogger(__name__)


# Conservative per-model USD costs in dollars per 1K tokens (rough averages).
# We deliberately err high; the budget is a guardrail, not an invoice.
_DEFAULT_RATES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.00015, 0.0006),
    "gpt-4o": (0.005, 0.015),
    "gpt-4.1-mini": (0.0004, 0.0016),
    "gpt-4.1": (0.0025, 0.01),
    "llama-3.3-70b-versatile": (0.00059, 0.00079),
    "llama-3.1-8b-instant": (0.00005, 0.00008),
    "mixtral-8x7b-32768": (0.00024, 0.00024),
}


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    rate_in, rate_out = _DEFAULT_RATES.get(model, (0.001, 0.002))
    return (prompt_tokens / 1000) * rate_in + (completion_tokens / 1000) * rate_out


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str | None = None
    tokens_used: int = 0
    usd_used: float = 0.0


class BudgetExceededError(RuntimeError):
    def __init__(self, reason: str, decision: BudgetDecision) -> None:
        super().__init__(reason)
        self.decision = decision


class _LocalCounter:
    def __init__(self) -> None:
        self._tokens: dict[str, int] = defaultdict(int)
        self._usd: dict[str, float] = defaultdict(float)
        self._lock = threading.Lock()

    def incr_tokens(self, key: str, value: int) -> int:
        with self._lock:
            self._tokens[key] += value
            return self._tokens[key]

    def incr_usd(self, key: str, value: float) -> float:
        with self._lock:
            self._usd[key] += value
            return self._usd[key]

    def get_tokens(self, key: str) -> int:
        with self._lock:
            return self._tokens.get(key, 0)

    def get_usd(self, key: str) -> float:
        with self._lock:
            return self._usd.get(key, 0.0)

    def reset(self) -> None:
        with self._lock:
            self._tokens.clear()
            self._usd.clear()


_local_counter = _LocalCounter()


class TenantBudgetTracker:
    """Track tokens + USD spend per (organization, day)."""

    def __init__(self, settings: Settings | None = None, redis_client=None) -> None:
        self._settings = settings or get_settings()
        self._redis = redis_client
        self._tried_redis = redis_client is not None

    def _today(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d")

    def _tokens_key(self, organization_id: str) -> str:
        return f"llm:tokens:{organization_id}:{self._today()}"

    def _usd_key(self, organization_id: str) -> str:
        return f"llm:usd:{organization_id}:{self._today()}"

    def _redis_or_none(self):
        if self._redis is not None:
            return self._redis
        if self._tried_redis:
            return None
        self._tried_redis = True
        try:  # pragma: no cover - environmental
            import redis  # type: ignore

            self._redis = redis.from_url(self._settings.redis_url, socket_timeout=0.25)
            self._redis.ping()
            return self._redis
        except Exception as exc:  # pragma: no cover - environmental
            logger.info("Budget tracker falling back to local counters: %s", exc)
            self._redis = None
            return None

    def check_and_reserve(
        self,
        organization_id: str,
        *,
        estimated_tokens: int,
        estimated_usd: float,
    ) -> BudgetDecision:
        """Return whether a call is within budget; does NOT increment counters."""

        tokens_used, usd_used = self.usage(organization_id)
        if tokens_used + estimated_tokens > self._settings.llm_daily_token_budget:
            return BudgetDecision(
                allowed=False,
                reason="token_budget_exceeded",
                tokens_used=tokens_used,
                usd_used=usd_used,
            )
        if usd_used + estimated_usd > self._settings.llm_daily_usd_budget:
            return BudgetDecision(
                allowed=False,
                reason="usd_budget_exceeded",
                tokens_used=tokens_used,
                usd_used=usd_used,
            )
        return BudgetDecision(allowed=True, tokens_used=tokens_used, usd_used=usd_used)

    def record_usage(
        self,
        organization_id: str,
        *,
        tokens: int,
        usd: float,
    ) -> BudgetDecision:
        """Increment counters and return current usage."""

        tokens_used = self._incr_tokens(organization_id, max(tokens, 0))
        usd_used = self._incr_usd(organization_id, max(usd, 0.0))
        try:
            from apps.api.app.observability.metrics_registry import get_metrics_registry

            get_metrics_registry().counter(
                "llm_tokens_total",
                "Total tokens consumed across LLM calls.",
            ).inc(tokens, organization=organization_id)
        except Exception:  # pragma: no cover - metrics best-effort
            pass
        return BudgetDecision(allowed=True, tokens_used=tokens_used, usd_used=usd_used)

    def usage(self, organization_id: str) -> tuple[int, float]:
        redis_client = self._redis_or_none()
        if redis_client is not None:
            try:
                tokens = int(redis_client.get(self._tokens_key(organization_id)) or 0)
                usd = float(redis_client.get(self._usd_key(organization_id)) or 0.0)
                return tokens, usd
            except Exception:  # pragma: no cover - environmental
                pass
        return (
            _local_counter.get_tokens(self._tokens_key(organization_id)),
            _local_counter.get_usd(self._usd_key(organization_id)),
        )

    def _incr_tokens(self, organization_id: str, value: int) -> int:
        key = self._tokens_key(organization_id)
        redis_client = self._redis_or_none()
        if redis_client is not None:
            try:
                new_value = int(redis_client.incrby(key, value))
                redis_client.expire(key, 60 * 60 * 36)
                return new_value
            except Exception:  # pragma: no cover - environmental
                pass
        return _local_counter.incr_tokens(key, value)

    def _incr_usd(self, organization_id: str, value: float) -> float:
        key = self._usd_key(organization_id)
        redis_client = self._redis_or_none()
        if redis_client is not None:
            try:
                # Use integer cents to keep the counter monotonic and avoid float drift.
                cents = int(round(value * 100))
                new_cents = int(redis_client.incrby(key, cents))
                redis_client.expire(key, 60 * 60 * 36)
                return new_cents / 100.0
            except Exception:  # pragma: no cover - environmental
                pass
        return _local_counter.incr_usd(key, value)


_tracker: TenantBudgetTracker | None = None


def get_budget_tracker() -> TenantBudgetTracker:
    global _tracker
    if _tracker is None:
        _tracker = TenantBudgetTracker()
    return _tracker


def reset_budget_tracker() -> None:
    global _tracker
    _tracker = None
    _local_counter.reset()


__all__ = [
    "BudgetDecision",
    "BudgetExceededError",
    "TenantBudgetTracker",
    "estimate_cost",
    "get_budget_tracker",
    "reset_budget_tracker",
]
