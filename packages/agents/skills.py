from apps.api.app.schemas import Citation


def summarize_with_citations(title: str, description: str, citations: list[Citation]) -> str:
    source_titles = ", ".join(citation.title for citation in citations[:2])
    return f"{title}: {description[:220]} Relevant sources: {source_titles}."


def classify_ticket(description: str) -> tuple[str, str]:
    text = description.lower()
    priority = "high" if any(term in text for term in ("outage", "down", "incident", "urgent")) else "medium"
    if any(term in text for term in ("invoice", "billing", "payment", "refund")):
        return "revenue_operations", priority
    if any(term in text for term in ("outage", "down", "incident")):
        return "platform_support", priority
    if any(term in text for term in ("compliance", "regulated", "audit")):
        return "compliance_review", "high"
    return "customer_operations", priority


def extract_document_fields(description: str) -> dict[str, str | list[str]]:
    return {
        "customer_name": "Acme Mutual",
        "policy_id": "POL-2026-1842",
        "requested_amount": "$32,400",
        "effective_date": "2026-05-01",
        "risk_flags": ["amount_over_threshold", "missing_signature"],
        "evidence": [description[:160]],
    }


def policy_decision(description: str) -> tuple[str, bool]:
    text = description.lower()
    needs_review = any(term in text for term in ("25000", "$25", "regulated", "exception"))
    if needs_review:
        return "Recommend conditional approval after manager and compliance review.", True
    return "Recommend approval under standard policy.", False


def reporting_summary(metrics: dict[str, float | int | str]) -> str:
    return (
        "Operations are stable with strong automation potential. "
        f"Automation rate is {metrics.get('automation_rate', 0)}%, "
        f"p95 latency is {metrics.get('p95_latency_seconds', 0)} seconds, and "
        f"override rate is {metrics.get('override_rate', 0)}%."
    )


def requires_human_review(confidence: float, priority: str, external_action: bool) -> bool:
    return confidence < 0.82 or priority == "high" or external_action
