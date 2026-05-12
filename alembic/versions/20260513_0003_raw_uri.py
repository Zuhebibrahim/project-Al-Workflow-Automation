"""knowledge_documents.raw_uri

Revision ID: 0003_raw_uri
Revises: 0002_oidc
Create Date: 2026-05-13 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_raw_uri"
down_revision: str | Sequence[str] | None = "0002_oidc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.add_column(sa.Column("raw_uri", sa.String(500), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.drop_column("raw_uri")
