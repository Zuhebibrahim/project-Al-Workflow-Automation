"""dead-letter queue

Revision ID: 0004_dlq
Revises: 0003_raw_uri
Create Date: 2026-05-14 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_dlq"
down_revision: str | Sequence[str] | None = "0003_raw_uri"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dead_letter_jobs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("job_id", sa.String(64), nullable=False, index=True),
        sa.Column("organization_id", sa.String(64), nullable=False, index=True),
        sa.Column("run_id", sa.String(64), nullable=False, index=True),
        sa.Column("queue", sa.String(64), nullable=False, server_default="workflows"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("dead_lettered_at", sa.DateTime, nullable=False, index=True),
        sa.Column("replayed_at", sa.DateTime, nullable=True),
        sa.Column("replayed_by", sa.String(200), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("dead_letter_jobs")
