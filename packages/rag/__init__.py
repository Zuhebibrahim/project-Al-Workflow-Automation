"""RAG package: knowledge ingestion, retrieval, and citations."""

from packages.rag.ingestion import KnowledgeIngestionService, chunk_text
from packages.rag.knowledge_base import DOCUMENTS, KnowledgeDocument, retrieve
from packages.rag.retriever import RetrievedChunk, TenantAwareRetriever

__all__ = [
    "DOCUMENTS",
    "KnowledgeDocument",
    "KnowledgeIngestionService",
    "RetrievedChunk",
    "TenantAwareRetriever",
    "chunk_text",
    "retrieve",
]
