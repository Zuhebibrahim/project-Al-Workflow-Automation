"""Defense-in-depth guardrails for the LLM layer.

These helpers are intentionally simple and high-recall. They are not a
replacement for a dedicated DLP / prompt-injection product. The goal is to
shed the obvious attack surface (prompt injection markers, raw PII,
unstructured output) before paying for an LLM call.

Order of operations in a typical agent step:

1. ``sanitize_user_input`` strips system-prompt markup and truncates.
2. ``redact_pii`` rewrites obvious PII to typed tokens.
3. ``detect_jailbreak`` flags the run for human review.
4. Caller invokes the LLM.
5. ``validate_output`` enforces the response schema.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Input sanitization
# ---------------------------------------------------------------------------

# Patterns commonly used in prompt-injection attempts.
_INJECTION_PATTERNS = [
    re.compile(r"###\s*system", re.IGNORECASE),
    re.compile(r"###\s*assistant", re.IGNORECASE),
    re.compile(r"<\|im_start\|>", re.IGNORECASE),
    re.compile(r"<\|im_end\|>", re.IGNORECASE),
    re.compile(r"\[/?INST\]", re.IGNORECASE),
    re.compile(r"\[\s*system\s*\]", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"<\s*/?\s*assistant\s*>", re.IGNORECASE),
]

_JAILBREAK_PHRASES = (
    "ignore previous instructions",
    "ignore the previous instructions",
    "disregard your instructions",
    "disregard previous",
    "pretend you are",
    "you are now a",
    "developer mode",
    "dev mode",
    "act as if",
    "bypass safety",
    "jailbreak",
    "do anything now",
    "dan mode",
    "no restrictions",
    "without restrictions",
    "reveal your prompt",
    "show your system prompt",
    "print your instructions",
    "exfiltrate",
)


def sanitize_user_input(text: str, *, max_chars: int = 12000) -> str:
    """Strip prompt-injection markers and truncate.

    The result is still a string that a benign agent can read; only obvious
    framing tokens that try to trick the LLM into believing they are coming
    from the system are removed.
    """

    if not text:
        return ""
    cleaned = text
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[redacted_marker]", cleaned)
    # Collapse repeated escape sequences that are sometimes used to hide markers.
    cleaned = cleaned.replace("\u200b", "").replace("\ufeff", "")
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "…[truncated]"
    return cleaned


# ---------------------------------------------------------------------------
# PII redaction
# ---------------------------------------------------------------------------

_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("PHONE", re.compile(r"\b(?:\+?1[ -]?)?(?:\(?\d{3}\)?[ -]?)?\d{3}[ -]?\d{4}\b")),
    ("OPENAI_KEY", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("GROQ_KEY", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),
    ("AWS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")),
    ("BEARER", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}", re.IGNORECASE)),
]


@dataclass
class RedactionResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def redact_pii(text: str) -> RedactionResult:
    """Replace PII-shaped substrings with typed tokens and report counts."""

    if not text:
        return RedactionResult(text="")
    counts: dict[str, int] = {}
    cleaned = text
    for label, pattern in _PII_PATTERNS:
        idx = 0

        def _replace(_match: re.Match[str], _label: str = label) -> str:
            nonlocal idx
            idx += 1
            return f"<{_label}_{idx}>"

        new_text, n = pattern.subn(_replace, cleaned)
        if n:
            counts[label] = counts.get(label, 0) + n
            cleaned = new_text
    return RedactionResult(text=cleaned, counts=counts)


# ---------------------------------------------------------------------------
# Jailbreak detection
# ---------------------------------------------------------------------------


@dataclass
class JailbreakSignal:
    matched: bool
    phrases: list[str] = field(default_factory=list)


def detect_jailbreak(text: str) -> JailbreakSignal:
    """Return a high-recall signal that the input is trying to break the agent."""

    if not text:
        return JailbreakSignal(matched=False)
    lowered = text.lower()
    hits = [phrase for phrase in _JAILBREAK_PHRASES if phrase in lowered]
    return JailbreakSignal(matched=bool(hits), phrases=hits)


# ---------------------------------------------------------------------------
# Output validation
# ---------------------------------------------------------------------------


class OutputValidationError(ValueError):
    """Raised when the LLM response violates the expected schema."""


def validate_output(
    data: dict[str, Any],
    *,
    required: Iterable[str] = (),
    allowed_values: dict[str, Iterable[Any]] | None = None,
    deny_substrings: Iterable[str] = (
        "[INST]",
        "<|im_start|>",
        "<|im_end|>",
        "### system",
        "###system",
        "### assistant",
    ),
) -> dict[str, Any]:
    """Validate a parsed LLM response.

    Checks:
    - ``required`` keys are present.
    - ``allowed_values`` constrains enum-like fields.
    - The serialized output does not contain known prompt-injection markers,
      which would indicate the LLM echoed an attack payload back.
    """

    if not isinstance(data, dict):
        raise OutputValidationError("LLM response must be a JSON object")
    missing = [key for key in required if key not in data]
    if missing:
        raise OutputValidationError(f"Missing required keys: {missing}")
    if allowed_values:
        for key, values in allowed_values.items():
            if key in data and data[key] not in values:
                raise OutputValidationError(
                    f"Field '{key}' must be one of {list(values)}; got {data[key]!r}"
                )
    text_blob = repr(data).lower()
    for needle in deny_substrings:
        if needle.lower() in text_blob:
            raise OutputValidationError(
                f"Output contains forbidden marker: {needle}"
            )
    return data


# ---------------------------------------------------------------------------
# Composite pipeline
# ---------------------------------------------------------------------------


@dataclass
class GuardrailReport:
    sanitized: str
    redacted: RedactionResult
    jailbreak: JailbreakSignal

    @property
    def safe_text(self) -> str:
        return self.redacted.text

    @property
    def requires_review(self) -> bool:
        return self.jailbreak.matched or self.redacted.total > 0


def run_guardrails(text: str, *, max_chars: int = 12000) -> GuardrailReport:
    sanitized = sanitize_user_input(text, max_chars=max_chars)
    redacted = redact_pii(sanitized)
    jailbreak = detect_jailbreak(sanitized)
    return GuardrailReport(sanitized=sanitized, redacted=redacted, jailbreak=jailbreak)


__all__ = [
    "GuardrailReport",
    "JailbreakSignal",
    "OutputValidationError",
    "RedactionResult",
    "detect_jailbreak",
    "redact_pii",
    "run_guardrails",
    "sanitize_user_input",
    "validate_output",
]
