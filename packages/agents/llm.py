"""LLM client wrapper with deterministic fallbacks and security guardrails."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol, TypedDict, runtime_checkable

from apps.api.app.config import get_settings
from packages.agents.budgets import (
    estimate_cost,
    get_budget_tracker,
)
from packages.agents.guardrails import (
    GuardrailReport,
    OutputValidationError,
    run_guardrails,
    validate_output,
)

logger = logging.getLogger(__name__)

# Environments in which the strict contract is relaxed (so unit tests and
# local exploration can call ``complete_structured`` with the canonical
# "anonymous" tenant).
_LAX_ENVS = frozenset({"local", "test"})


class LLMSecurityError(RuntimeError):
    """Raised when a configuration violates the LLM security policy."""


class LLMContractError(RuntimeError):
    """Raised when a caller violates the strict ``complete_structured`` contract."""


class CompleteStructuredCall(TypedDict, total=False):
    """Typed payload for ``LLMClient.complete_structured``.

    The contract is intentionally strict: every production call site must
    supply ``system``, ``user``, ``schema``, ``required_keys`` and
    ``organization_id``. ``fallback`` is required by the runtime but lives
    on the kwargs surface for ergonomic reasons.
    """

    system: str
    user: str
    schema: dict[str, Any]
    fallback: dict[str, Any]
    organization_id: str
    required_keys: tuple[str, ...]
    allowed_values: dict[str, Iterable[Any]] | None
    temperature: float | None


@runtime_checkable
class StructuredSkill(Protocol):
    """Protocol satisfied by every skill that wraps ``complete_structured``."""

    def __call__(self, description: str, *, organization_id: str) -> dict[str, Any]: ...


@dataclass
class StructuredCompletion:
    text: str
    data: dict[str, Any]
    model: str
    used_llm: bool
    guardrail_report: GuardrailReport | None = None
    tokens_used: int = 0
    usd_used: float = 0.0


def _normalize_base_url(value: str | None) -> str:
    if not value:
        return "https://api.openai.com/v1"
    return value.rstrip("/")


class LLMClient:
    """Thin OpenAI wrapper with timeout, retry, allowlist, and budgets."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        enabled: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.openai_api_key
        self.base_url = _normalize_base_url(settings.openai_base_url)
        self.model = model or settings.model_name
        self.enabled = enabled if enabled is not None else settings.llm_enabled
        self.timeout = timeout if timeout is not None else settings.llm_timeout_seconds
        self.max_retries = max_retries if max_retries is not None else settings.llm_max_retries
        self.max_input_chars = settings.llm_max_input_chars
        self.max_output_tokens = settings.llm_max_output_tokens
        self.max_temperature = settings.llm_max_temperature
        self.allowed_base_urls = {
            _normalize_base_url(u) for u in (settings.llm_allowed_base_urls or [])
        }
        self.allowed_models = set(settings.llm_allowed_models or [])
        self._client = None
        self._enforce_allowlist()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def _enforce_allowlist(self) -> None:
        if not self.enabled:
            return
        if self.allowed_base_urls and self.base_url not in self.allowed_base_urls:
            raise LLMSecurityError(
                f"Configured LLM base_url {self.base_url!r} is not in the allowlist: "
                f"{sorted(self.allowed_base_urls)}"
            )
        if self.allowed_models and self.model not in self.allowed_models:
            raise LLMSecurityError(
                f"Configured LLM model {self.model!r} is not in the allowlist: "
                f"{sorted(self.allowed_models)}"
            )

    def _get_client(self):
        if self._client is not None:
            return self._client
        if not self.enabled or not self.api_key:
            return None
        try:
            from openai import OpenAI  # type: ignore

            kwargs: dict[str, Any] = {
                "api_key": self.api_key,
                "timeout": self.timeout,
                "max_retries": min(self.max_retries, 3),
            }
            if self.base_url and self.base_url != "https://api.openai.com/v1":
                kwargs["base_url"] = self.base_url
            self._client = OpenAI(**kwargs)
            return self._client
        except Exception as exc:  # pragma: no cover - environmental
            logger.warning("Failed to initialize OpenAI client: %s", self._scrub_secret(exc))
            return None

    def _scrub_secret(self, value: Any) -> str:
        text = str(value)
        if not self.api_key:
            return text
        return text.replace(self.api_key, "***redacted***")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def complete_structured(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        fallback: dict[str, Any],
        organization_id: str = "anonymous",
        required_keys: Iterable[str] = (),
        allowed_values: dict[str, Iterable[Any]] | None = None,
        temperature: float | None = None,
    ) -> StructuredCompletion:
        """Call the LLM with structured-output mode, falling back deterministically.

        Applies:
        - input sanitization and PII redaction (input only; system prompt is trusted)
        - per-tenant budget check
        - temperature clamp + max-tokens cap
        - response schema validation (required keys, enum constraints, marker scan)

        Contract (raised as :class:`LLMContractError` outside ``local``/``test``):
        - ``required_keys`` must be non-empty.
        - ``organization_id`` must be a real tenant (not ``"anonymous"``).
        """

        settings = get_settings()
        required_keys_tuple = tuple(required_keys)
        if settings.app_env not in _LAX_ENVS:
            if not required_keys_tuple:
                raise LLMContractError(
                    "complete_structured(required_keys=...) must be non-empty outside local/test"
                )
            if organization_id in {"", "anonymous"}:
                raise LLMContractError(
                    "complete_structured(organization_id=...) must be a real tenant outside local/test"
                )
        report = run_guardrails(user, max_chars=self.max_input_chars)
        safe_user = report.safe_text if settings.llm_redact_pii else report.sanitized
        clamped_temperature = min(temperature if temperature is not None else 0.2, self.max_temperature)

        # Budget gate (pre-call)
        prompt_tokens_estimate = max(len(safe_user) // 4, 1)
        completion_tokens_estimate = self.max_output_tokens
        cost_estimate = estimate_cost(self.model, prompt_tokens_estimate, completion_tokens_estimate)
        tracker = get_budget_tracker()
        decision = tracker.check_and_reserve(
            organization_id,
            estimated_tokens=prompt_tokens_estimate + completion_tokens_estimate,
            estimated_usd=cost_estimate,
        )
        if not decision.allowed:
            try:
                from apps.api.app.observability.metrics_registry import get_metrics_registry

                get_metrics_registry().counter(
                    "llm_budget_exceeded_total",
                    "LLM calls rejected because the tenant budget was exceeded.",
                ).inc(reason=decision.reason or "unknown", organization=organization_id)
            except Exception:  # pragma: no cover - metrics best-effort
                pass
            logger.warning(
                "LLM budget exceeded for org=%s reason=%s; using fallback",
                organization_id,
                decision.reason,
            )
            return self._fallback_completion(fallback, report=report)

        client = self._get_client()
        if client is None:
            return self._fallback_completion(fallback, report=report)

        try:
            response = client.chat.completions.create(
                model=self.model,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            system
                            + "\nRespond as valid JSON conforming to this schema: "
                            + json.dumps(schema)
                        ),
                    },
                    {"role": "user", "content": safe_user},
                ],
                temperature=clamped_temperature,
                max_tokens=self.max_output_tokens,
            )
        except Exception as exc:  # pragma: no cover - environmental
            try:
                from apps.api.app.observability.metrics_registry import get_metrics_registry

                get_metrics_registry().counter(
                    "llm_call_errors_total",
                    "LLM API errors.",
                ).inc(model=self.model)
            except Exception:  # pragma: no cover - metrics best-effort
                pass
            logger.warning("LLM call failed (%s); using fallback", self._scrub_secret(exc))
            return self._fallback_completion(fallback, report=report)

        try:
            text = response.choices[0].message.content or "{}"
            data = json.loads(text)
            validate_output(
                data,
                required=required_keys_tuple,
                allowed_values=allowed_values,
            )
        except (json.JSONDecodeError, OutputValidationError) as exc:
            logger.warning("LLM output validation failed (%s); using fallback", exc)
            try:
                from apps.api.app.observability.metrics_registry import get_metrics_registry

                get_metrics_registry().counter(
                    "llm_output_invalid_total",
                    "LLM responses that failed schema validation.",
                ).inc(model=self.model)
            except Exception:  # pragma: no cover - metrics best-effort
                pass
            return self._fallback_completion(fallback, report=report)

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", prompt_tokens_estimate) if usage else prompt_tokens_estimate
        completion_tokens = (
            getattr(usage, "completion_tokens", 0) if usage else 0
        )
        cost = estimate_cost(self.model, prompt_tokens, completion_tokens)
        tracker.record_usage(
            organization_id,
            tokens=prompt_tokens + completion_tokens,
            usd=cost,
        )
        try:
            from apps.api.app.observability.metrics_registry import get_metrics_registry
            from apps.api.app.security.anomaly import get_cost_spike_detector

            get_metrics_registry().counter(
                "llm_call_total",
                "LLM calls completed successfully.",
            ).inc(model=self.model, organization=organization_id)
            get_cost_spike_detector().record(cost)
        except Exception:  # pragma: no cover - metrics best-effort
            pass

        return StructuredCompletion(
            text=text,
            data=data,
            model=self.model,
            used_llm=True,
            guardrail_report=report,
            tokens_used=prompt_tokens + completion_tokens,
            usd_used=cost,
        )

    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Return embedding vectors. Falls back to hashed bag-of-words when LLM is off."""

        client = self._get_client()
        if client is None or not texts:
            return [_hashed_embedding(text) for text in texts]
        try:
            settings = get_settings()
            embedding_model = model or settings.embedding_model
            response = client.embeddings.create(model=embedding_model, input=texts)
            return [item.embedding for item in response.data]
        except Exception as exc:  # pragma: no cover - environmental
            logger.warning("Embedding call failed (%s); using hashed fallback", self._scrub_secret(exc))
            return [_hashed_embedding(text) for text in texts]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _fallback_completion(
        self,
        fallback: dict[str, Any],
        *,
        report: GuardrailReport | None = None,
    ) -> StructuredCompletion:
        return StructuredCompletion(
            text=fallback.get("_text", ""),
            data=fallback,
            model="fallback",
            used_llm=False,
            guardrail_report=report,
        )


def _hashed_embedding(text: str, dimensions: int = 128) -> list[float]:
    """Deterministic vector built from token hashing (used when no LLM)."""

    import hashlib

    vector = [0.0] * dimensions
    for token in text.lower().split():
        digest = hashlib.md5(token.encode("utf-8"), usedforsecurity=False).digest()
        for i, byte in enumerate(digest[:8]):
            vector[(i * 7 + byte) % dimensions] += (byte / 255.0) - 0.5
    norm = sum(value * value for value in vector) ** 0.5 or 1.0
    return [value / norm for value in vector]


_default_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _default_client
    if _default_client is None:
        _default_client = LLMClient()
    return _default_client


def reset_llm_client() -> None:
    global _default_client
    _default_client = None


__all__ = [
    "CompleteStructuredCall",
    "LLMClient",
    "LLMContractError",
    "LLMSecurityError",
    "StructuredCompletion",
    "StructuredSkill",
    "get_llm_client",
    "reset_llm_client",
]
