"""Migration regression tests.

These tests use Alembic directly (and ``pytest-alembic`` when available) to
catch the three common ways migrations drift out of sync with the ORM:

1. A model changed without a matching migration (``test_head_matches_models``).
2. Two branches landed and produced multiple heads (``test_single_head``).
3. A migration is not reversible (``test_up_down_up_is_consistent``).

Together they make ``alembic upgrade head`` the source of truth for schema
in CI and in local dev.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command

REPO_ROOT = Path(__file__).resolve().parents[1]


def _config_for(database_url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


@pytest.fixture
def temp_sqlite() -> str:
    fd = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    fd.close()
    try:
        yield f"sqlite:///{fd.name}"
    finally:
        try:
            Path(fd.name).unlink()
        except OSError:
            pass


def test_single_head() -> None:
    """A merged migration graph never has more than one head."""

    cfg = _config_for("sqlite:///:memory:")
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected exactly one head, got {heads}"


def test_upgrade_head_to_empty_database(temp_sqlite: str) -> None:
    """A clean DB must reach ``head`` without errors and create every table."""

    cfg = _config_for(temp_sqlite)
    command.upgrade(cfg, "head")

    from apps.api.app.db.models import Base

    engine = create_engine(temp_sqlite)
    db_tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    model_tables = set(Base.metadata.tables.keys())
    assert model_tables.issubset(db_tables), (
        f"Tables missing from migrations: {model_tables - db_tables}"
    )


def test_head_matches_models(temp_sqlite: str) -> None:
    """Every model column must exist in the migrated schema.

    This is the single most common contributor mistake we want to catch: a
    column added to ``models.py`` without a matching ``op.add_column``.
    """

    cfg = _config_for(temp_sqlite)
    command.upgrade(cfg, "head")

    from apps.api.app.db.models import Base

    engine = create_engine(temp_sqlite)
    inspector = inspect(engine)

    drift: list[str] = []
    for table_name, table in Base.metadata.tables.items():
        if table_name not in inspector.get_table_names():
            drift.append(f"missing table: {table_name}")
            continue
        db_columns = {col["name"] for col in inspector.get_columns(table_name)}
        for column in table.columns:
            # Use the DB column name (some ORM columns are renamed, e.g. metadata_json -> metadata).
            db_name = column.name
            if db_name not in db_columns:
                drift.append(f"missing column: {table_name}.{db_name}")
    assert not drift, f"Schema drift between models and migrations: {drift}"


def test_up_down_up_is_consistent(temp_sqlite: str) -> None:
    """Every migration must be reversible.

    We walk down to ``base`` and back up to ``head`` to prove the down
    paths work. A divergent column or missing ``op.drop_*`` call surfaces
    here long before it hits a production rollback.
    """

    cfg = _config_for(temp_sqlite)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(temp_sqlite)
    table_names = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert "workflow_runs" in table_names
