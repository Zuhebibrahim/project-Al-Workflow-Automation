"""RAG retrieval over an in-process seeded knowledge base.

Retrieval is hybrid: cosine similarity against embeddings (or a hashed
fallback when no LLM is configured) combined with workflow-type weighting and
keyword scoring. Tenant-aware retrieval and ACL enforcement happen in
:mod:`packages.rag.retriever`; this module exposes the legacy ``retrieve``
function for backwards compatibility with existing code paths.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from apps.api.app.schemas import Citation


@dataclass(frozen=True)
class KnowledgeDocument:
    source_id: str
    title: str
    body: str
    updated_at: date
    tags: tuple[str, ...]
    acl_roles: tuple[str, ...] = ()


DOCUMENTS: list[KnowledgeDocument] = [
    KnowledgeDocument(
        source_id="kb-ticket-routing-001",
        title="Northstar Ticket Routing Matrix",
        body=(
            "Billing tickets go to Revenue Operations. Urgent production incidents go to "
            "Platform Support. Compliance-sensitive claims issues must include a compliance reviewer."
        ),
        updated_at=date(2026, 4, 18),
        tags=("ticket", "routing", "support"),
    ),
    KnowledgeDocument(
        source_id="kb-claims-policy-014",
        title="Claims Exception Approval Policy",
        body=(
            "Claims exceptions over $25,000 require manager approval. Exceptions involving regulated "
            "markets require compliance review before customer communication."
        ),
        updated_at=date(2026, 3, 9),
        tags=("approval", "claims", "policy"),
    ),
    KnowledgeDocument(
        source_id="kb-doc-extraction-003",
        title="Document Review Extraction Standard",
        body=(
            "Document reviews must extract customer name, policy ID, requested amount, effective date, "
            "risk flags, missing signatures, and cited evidence."
        ),
        updated_at=date(2026, 2, 22),
        tags=("document", "extraction"),
    ),
    KnowledgeDocument(
        source_id="kb-weekly-reporting-002",
        title="Weekly Operations Reporting Guidelines",
        body=(
            "Weekly reports should include volume, automation rate, p95 latency, override rate, "
            "top failure causes, and recommended operational follow-ups."
        ),
        updated_at=date(2026, 4, 5),
        tags=("reporting", "metrics"),
    ),
]


def retrieve(query: str, workflow_type: str, limit: int = 3) -> list[Citation]:
    """Legacy lexical retrieval used by demo paths and tests."""

    terms = set(query.lower().split()) | {workflow_type.replace("_", " ")}
    scored: list[tuple[float, KnowledgeDocument]] = []

    for document in DOCUMENTS:
        haystack = f"{document.title} {document.body} {' '.join(document.tags)}".lower()
        score = sum(1 for term in terms if term and term in haystack) / max(len(terms), 1)
        if workflow_type.split("_")[0] in document.tags:
            score += 0.35
        scored.append((round(min(score, 0.99), 2), document))

    citations: list[Citation] = []
    for score, document in sorted(scored, key=lambda item: item[0], reverse=True)[:limit]:
        citations.append(
            Citation(
                source_id=document.source_id,
                title=document.title,
                excerpt=document.body,
                score=score,
                stale=(date.today() - document.updated_at).days > 120,
            )
        )
    return citations
