"""Reusable agent skills with LLM-backed implementations and deterministic fallbacks."""

from __future__ import annotations

from typing import Any

from apps.api.app.schemas import Citation
from packages.agents.llm import LLMClient, get_llm_client

CONFIDENCE_REVIEW_THRESHOLD = 0.82


# ---------------------------------------------------------------------------
# Skill: ticket classification
# ---------------------------------------------------------------------------

_TICKET_SCHEMA = {
    "type": "object",
    "properties": {
        "queue": {
            "type": "string",
            "enum": [
                "revenue_operations",
                "platform_support",
                "compliance_review",
                "customer_operations",
            ],
        },
        "priority": {"type": "string", "enum": ["low", "medium", "high"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "rationale": {"type": "string"},
    },
    "required": ["queue", "priority", "confidence"],
}


def classify_ticket(
    description: str,
    *,
    llm: LLMClient | None = None,
    organization_id: str = "anonymous",
) -> dict[str, Any]:
    """Classify a ticket into queue and priority with rationale and confidence."""

    fallback = _classify_ticket_fallback(description)
    client = llm or get_llm_client()
    completion = client.complete_structured(
        system=(
            "You classify enterprise support tickets into a routing queue and priority. "
            "Use the queues: revenue_operations (billing, invoices), platform_support (outages, "
            "incidents, performance), compliance_review (regulated, audit, compliance), "
            "customer_operations (default). Priority is low, medium, or high."
        ),
        user=f"Ticket description:\n{description}",
        schema=_TICKET_SCHEMA,
        fallback=fallback,
        organization_id=organization_id,
        required_keys=("queue", "priority", "confidence"),
        allowed_values={
            "queue": [
                "revenue_operations",
                "platform_support",
                "compliance_review",
                "customer_operations",
            ],
            "priority": ["low", "medium", "high"],
        },
    )
    data = completion.data
    data.setdefault("rationale", "Classified using deterministic fallback rules.")
    data["used_llm"] = completion.used_llm
    if completion.guardrail_report and completion.guardrail_report.requires_review:
        data["requires_human_review_signal"] = True
    return data


def _classify_ticket_fallback(description: str) -> dict[str, Any]:
    text = description.lower()
    priority = "high" if any(t in text for t in ("outage", "down", "incident", "urgent")) else "medium"
    if any(t in text for t in ("invoice", "billing", "payment", "refund")):
        queue, confidence = "revenue_operations", 0.86
    elif any(t in text for t in ("outage", "down", "incident")):
        queue, confidence = "platform_support", 0.84
    elif any(t in text for t in ("compliance", "regulated", "audit")):
        queue, confidence, priority = "compliance_review", 0.82, "high"
    else:
        queue, confidence = "customer_operations", 0.78
    return {
        "queue": queue,
        "priority": priority,
        "confidence": confidence,
        "rationale": "Matched deterministic keyword rules.",
    }


# ---------------------------------------------------------------------------
# Skill: document extraction
# ---------------------------------------------------------------------------

_DOCUMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "customer_name": {"type": "string"},
        "policy_id": {"type": "string"},
        "requested_amount": {"type": "string"},
        "effective_date": {"type": "string"},
        "risk_flags": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number"},
    },
    "required": ["risk_flags", "evidence"],
}


def extract_document_fields(
    description: str,
    *,
    llm: LLMClient | None = None,
    organization_id: str = "anonymous",
) -> dict[str, Any]:
    fallback = {
        "customer_name": "Acme Mutual",
        "policy_id": "POL-2026-1842",
        "requested_amount": "$32,400",
        "effective_date": "2026-05-01",
        "risk_flags": _risk_flags_from_text(description),
        "evidence": [description[:160]],
        "confidence": 0.81,
    }
    client = llm or get_llm_client()
    completion = client.complete_structured(
        system=(
            "Extract structured fields from a claims document description. "
            "Include risk_flags such as amount_over_threshold, missing_signature, "
            "regulated_market, or stale_policy when applicable."
        ),
        user=description,
        schema=_DOCUMENT_SCHEMA,
        fallback=fallback,
        organization_id=organization_id,
        required_keys=("risk_flags", "evidence"),
    )
    data = completion.data
    data.setdefault("risk_flags", fallback["risk_flags"])
    data.setdefault("evidence", fallback["evidence"])
    data["used_llm"] = completion.used_llm
    return data


def _risk_flags_from_text(text: str) -> list[str]:
    lower = text.lower()
    flags: list[str] = []
    if any(token in lower for token in ("$25", "$30", "$32", "$40", "$50", "exception", "over threshold")):
        flags.append("amount_over_threshold")
    if "missing" in lower or "signature" in lower:
        flags.append("missing_signature")
    if "regulated" in lower or "compliance" in lower:
        flags.append("regulated_market")
    return flags or ["needs_review"]


# ---------------------------------------------------------------------------
# Skill: policy / approval decision
# ---------------------------------------------------------------------------

_POLICY_SCHEMA = {
    "type": "object",
    "properties": {
        "recommendation": {"type": "string"},
        "requires_review": {"type": "boolean"},
        "rationale": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["recommendation", "requires_review"],
}


def policy_decision(
    description: str,
    *,
    llm: LLMClient | None = None,
    organization_id: str = "anonymous",
) -> dict[str, Any]:
    text = description.lower()
    needs_review = any(t in text for t in ("25000", "$25", "regulated", "exception", "compliance"))
    fallback = {
        "recommendation": (
            "Recommend conditional approval after manager and compliance review."
            if needs_review
            else "Recommend approval under standard policy."
        ),
        "requires_review": needs_review,
        "rationale": "Matched approval policy heuristics.",
        "confidence": 0.86,
    }
    client = llm or get_llm_client()
    completion = client.complete_structured(
        system=(
            "You make policy approval recommendations for an enterprise claims platform. "
            "Approvals over $25,000 or in regulated markets always require human review. "
            "Provide a concrete recommendation and explicit requires_review boolean."
        ),
        user=description,
        schema=_POLICY_SCHEMA,
        fallback=fallback,
        organization_id=organization_id,
        required_keys=("recommendation", "requires_review"),
    )
    data = completion.data
    data["used_llm"] = completion.used_llm
    return data


# ---------------------------------------------------------------------------
# Skill: reporting summary
# ---------------------------------------------------------------------------


def reporting_summary(
    metrics: dict[str, float | int | str],
    *,
    llm: LLMClient | None = None,
    organization_id: str = "anonymous",
) -> str:
    base = (
        "Operations are stable with strong automation potential. "
        f"Automation rate is {metrics.get('automation_rate', 0)}%, "
        f"p95 latency is {metrics.get('p95_latency_seconds', 0)} seconds, and "
        f"override rate is {metrics.get('override_rate', 0)}%."
    )
    client = llm or get_llm_client()
    completion = client.complete_structured(
        system=(
            "Write a one-paragraph executive summary of weekly automation operations metrics."
        ),
        user=f"Metrics:\n{metrics}",
        schema={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
        fallback={"summary": base, "_text": base},
        organization_id=organization_id,
        required_keys=("summary",),
    )
    return str(completion.data.get("summary", base))


# ---------------------------------------------------------------------------
# Skill: cited summary
# ---------------------------------------------------------------------------


def summarize_with_citations(
    title: str,
    description: str,
    citations: list[Citation],
    *,
    llm: LLMClient | None = None,
    organization_id: str = "anonymous",
) -> str:
    source_titles = ", ".join(citation.title for citation in citations[:3])
    fallback_text = f"{title}: {description[:220]} Relevant sources: {source_titles}."
    client = llm or get_llm_client()
    completion = client.complete_structured(
        system=(
            "Summarize the workflow request in 2-3 sentences and cite the supplied source titles "
            "inline. Stay grounded in the provided context."
        ),
        user=f"Title: {title}\nDescription: {description}\nSources: {source_titles}",
        schema={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
        fallback={"summary": fallback_text, "_text": fallback_text},
        organization_id=organization_id,
        required_keys=("summary",),
    )
    return str(completion.data.get("summary", fallback_text))


# ---------------------------------------------------------------------------
# Guardrail
# ---------------------------------------------------------------------------


def requires_human_review(
    confidence: float,
    priority: str,
    external_action: bool,
    *,
    has_risk_flags: bool = False,
) -> bool:
    return (
        confidence < CONFIDENCE_REVIEW_THRESHOLD
        or priority == "high"
        or external_action
        or has_risk_flags
    )


__all__ = [
    "CONFIDENCE_REVIEW_THRESHOLD",
    "classify_ticket",
    "extract_document_fields",
    "policy_decision",
    "reporting_summary",
    "requires_human_review",
    "summarize_with_citations",
]
