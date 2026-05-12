"""eval_results

Revision ID: 0005_eval_results
Revises: 0004_dlq
Create Date: 2026-05-15 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_eval_results"
down_revision: str | Sequence[str] | None = "0004_dlq"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "eval_results",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(64), nullable=False, index=True),
        sa.Column("organization_id", sa.String(64), nullable=False, index=True),
        sa.Column("metric", sa.String(64), nullable=False, index=True),
        sa.Column("score", sa.Float, nullable=False),
        sa.Column("judge_version", sa.String(32), nullable=False, server_default="v1"),
        sa.Column("rationale", sa.Text, nullable=True),
        sa.Column("evaluated_at", sa.DateTime, nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("eval_results")
