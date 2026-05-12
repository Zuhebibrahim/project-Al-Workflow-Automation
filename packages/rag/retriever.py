"""Tenant-aware RAG retriever with embeddings, ACLs, and freshness signals."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.db.models import KnowledgeChunkModel, KnowledgeDocumentModel
from apps.api.app.schemas import Citation
from packages.agents.llm import LLMClient, get_llm_client
from packages.rag.knowledge_base import DOCUMENTS, KnowledgeDocument


@dataclass
class RetrievedChunk:
    source_id: str
    title: str
    excerpt: str
    score: float
    stale: bool
    updated_at: date


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class TenantAwareRetriever:
    """Retrieve citations scoped to a tenant with ACL enforcement."""

    def __init__(
        self,
        session: Session | None = None,
        llm: LLMClient | None = None,
        seed_documents: list[KnowledgeDocument] | None = None,
    ) -> None:
        self.session = session
        self.llm = llm or get_llm_client()
        self.seed_documents = seed_documents or DOCUMENTS

    def retrieve(
        self,
        *,
        organization_id: str,
        query: str,
        workflow_type: str = "ticket_triage",
        role: str = "member",
        limit: int = 5,
    ) -> list[Citation]:
        candidates = self._gather_candidates(organization_id, role, query)
        if not candidates:
            return []
        query_embedding = self.llm.embed([query])[0]
        ranked = sorted(
            (
                (
                    self._score(chunk, query, query_embedding, workflow_type),
                    chunk,
                )
                for chunk in candidates
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        citations: list[Citation] = []
        for score, chunk in ranked[:limit]:
            citations.append(
                Citation(
                    source_id=chunk.source_id,
                    title=chunk.title,
                    excerpt=chunk.excerpt,
                    score=round(min(score, 0.99), 2),
                    stale=chunk.stale,
                )
            )
        return citations

    def _gather_candidates(self, organization_id: str, role: str, query: str) -> list[RetrievedChunk]:
        if self.session is not None:
            stmt = (
                select(KnowledgeDocumentModel, KnowledgeChunkModel)
                .join(KnowledgeChunkModel, KnowledgeChunkModel.document_id == KnowledgeDocumentModel.id)
                .where(KnowledgeDocumentModel.organization_id == organization_id)
            )
            results: list[RetrievedChunk] = []
            for doc, chunk in self.session.execute(stmt).all():
                if doc.acl_roles and role not in doc.acl_roles:
                    continue
                stale = (datetime.utcnow() - doc.updated_at).days > 120
                results.append(
                    RetrievedChunk(
                        source_id=doc.source_id,
                        title=doc.title,
                        excerpt=chunk.content,
                        score=0.0,
                        stale=stale,
                        updated_at=doc.updated_at.date() if isinstance(doc.updated_at, datetime) else doc.updated_at,
                    )
                )
            if results:
                return results

        # Fallback to seeded in-memory documents.
        results = []
        for doc in self.seed_documents:
            if doc.acl_roles and role not in doc.acl_roles:
                continue
            results.append(
                RetrievedChunk(
                    source_id=doc.source_id,
                    title=doc.title,
                    excerpt=doc.body,
                    score=0.0,
                    stale=(date.today() - doc.updated_at).days > 120,
                    updated_at=doc.updated_at,
                )
            )
        return results

    def _score(
        self,
        chunk: RetrievedChunk,
        query: str,
        query_embedding: list[float],
        workflow_type: str,
    ) -> float:
        chunk_embedding = self.llm.embed([chunk.excerpt])[0]
        semantic = _cosine(query_embedding, chunk_embedding)
        haystack = f"{chunk.title} {chunk.excerpt}".lower()
        terms = {term for term in query.lower().split() if len(term) > 2}
        lexical = sum(1 for term in terms if term in haystack) / max(len(terms), 1) if terms else 0
        bias = 0.15 if workflow_type.split("_")[0] in chunk.title.lower() else 0
        stale_penalty = 0.05 if chunk.stale else 0
        return max(semantic * 0.6 + lexical * 0.3 + bias - stale_penalty, 0)


__all__ = ["RetrievedChunk", "TenantAwareRetriever"]
