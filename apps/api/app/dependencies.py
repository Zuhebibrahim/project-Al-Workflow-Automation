"""FastAPI dependencies for sessions, repositories, and connectors."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from apps.api.app.db.session import get_session_factory
from apps.api.app.repository import (
    SqlAuditWriter,
    SqlWorkflowRepository,
)


def get_db_session() -> Iterator[Session]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_workflow_repository(session: Session) -> SqlWorkflowRepository:
    return SqlWorkflowRepository(session)


def get_audit_writer(session: Session) -> SqlAuditWriter:
    return SqlAuditWriter(session)


__all__ = ["get_audit_writer", "get_db_session", "get_workflow_repository"]
