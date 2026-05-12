"""RAG package: knowledge ingestion, retrieval, and citations."""

from packages.rag.ingestion import KnowledgeIngestionService, chunk_text
from packages.rag.knowledge_base import DOCUMENTS, KnowledgeDocument, retrieve
from packages.rag.retriever import RetrievedChunk, TenantAwareRetriever
from packages.rag.storage import (
    S3DocumentStore,
    UploadResult,
    get_document_store,
    reset_document_store,
)

__all__ = [
    "DOCUMENTS",
    "KnowledgeDocument",
    "KnowledgeIngestionService",
    "RetrievedChunk",
    "S3DocumentStore",
    "TenantAwareRetriever",
    "UploadResult",
    "chunk_text",
    "get_document_store",
    "reset_document_store",
    "retrieve",
]
