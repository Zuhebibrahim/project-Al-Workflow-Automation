"""Document ingestion: chunking, embedding, and tenant-aware storage."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.db.models import KnowledgeChunkModel, KnowledgeDocumentModel
from apps.api.app.schemas import KnowledgeDocumentIn, KnowledgeDocumentOut
from packages.agents.llm import LLMClient, get_llm_client
from packages.rag.storage import S3DocumentStore, get_document_store

logger = logging.getLogger(__name__)


def chunk_text(text: str, chunk_size: int = 480, overlap: int = 60) -> list[str]:
    """Naive chunker by word count with overlap to preserve context."""

    words = text.split()
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = min(len(words), start + chunk_size)
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = max(0, end - overlap)
    return chunks or [text]


class KnowledgeIngestionService:
    def __init__(
        self,
        session: Session,
        llm: LLMClient | None = None,
        document_store: S3DocumentStore | None = None,
    ) -> None:
        self.session = session
        self.llm = llm or get_llm_client()
        self.document_store = document_store or get_document_store()

    def upsert(self, organization_id: str, document: KnowledgeDocumentIn) -> KnowledgeDocumentOut:
        stmt = select(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.organization_id == organization_id,
            KnowledgeDocumentModel.source_id == document.source_id,
        )
        model = self.session.scalars(stmt).first()
        now = datetime.utcnow()

        # Upload the raw bytes before we touch Postgres so a failure here
        # produces a clean "no document" state rather than a half-written
        # row with no S3 backing.
        upload = self.document_store.put(organization_id, document.source_id, document.body)
        if upload.uri:
            logger.info(
                "knowledge.document.uploaded org=%s source=%s encrypted=%s",
                organization_id,
                document.source_id,
                upload.encrypted,
            )

        if model is None:
            model = KnowledgeDocumentModel(
                organization_id=organization_id,
                source_id=document.source_id,
                title=document.title,
                body=document.body,
                raw_uri=upload.uri,
                source_system=document.source_system,
                tags=document.tags,
                acl_roles=document.acl_roles,
                updated_at=now,
                created_at=now,
            )
            self.session.add(model)
            self.session.flush()
        else:
            model.title = document.title
            model.body = document.body
            if upload.uri:
                model.raw_uri = upload.uri
            model.source_system = document.source_system
            model.tags = document.tags
            model.acl_roles = document.acl_roles
            model.updated_at = now
            model.chunks.clear()
            self.session.flush()

        chunks = chunk_text(document.body)
        embeddings = self.llm.embed(chunks)
        for position, (text, vector) in enumerate(zip(chunks, embeddings)):
            self.session.add(
                KnowledgeChunkModel(
                    document_id=model.id,
                    organization_id=organization_id,
                    position=position,
                    content=text,
                    embedding=vector,
                )
            )
        self.session.flush()
        return self._to_schema(model)

    def list(self, organization_id: str) -> list[KnowledgeDocumentOut]:
        stmt = select(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.organization_id == organization_id
        )
        return [self._to_schema(row) for row in self.session.scalars(stmt).all()]

    def delete(self, organization_id: str, source_id: str) -> bool:
        stmt = select(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.organization_id == organization_id,
            KnowledgeDocumentModel.source_id == source_id,
        )
        model = self.session.scalars(stmt).first()
        if not model:
            return False
        self.session.delete(model)
        self.session.flush()
        return True

    def bulk_upsert(
        self, organization_id: str, documents: Sequence[KnowledgeDocumentIn]
    ) -> list[KnowledgeDocumentOut]:
        return [self.upsert(organization_id, document) for document in documents]

    def _to_schema(self, model: KnowledgeDocumentModel) -> KnowledgeDocumentOut:
        return KnowledgeDocumentOut(
            id=model.id,
            organization_id=model.organization_id,
            source_id=model.source_id,
            title=model.title,
            body=model.body,
            source_system=model.source_system,
            tags=list(model.tags or []),
            acl_roles=list(model.acl_roles or []),
            updated_at=model.updated_at,
        )


__all__ = ["KnowledgeIngestionService", "chunk_text"]
