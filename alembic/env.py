"""Alembic migration environment."""

from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from apps.api.app.config import get_settings
from apps.api.app.db.models import Base  # noqa: F401  (registers metadata)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Resolution order for the database URL:
#   1. Programmatic ``cfg.set_main_option("sqlalchemy.url", ...)`` (used by tests).
#   2. ``DATABASE_URL`` env var (CI + ad-hoc CLI usage like
#      ``DATABASE_URL=sqlite:///... alembic upgrade head``).
#   3. Application settings (default, also used by the running API).
#
# Without (2) the alembic.ini fallback wins, which historically pointed
# every CLI invocation at ``workflow.db`` regardless of the env var.
_explicit_url = config.get_main_option("sqlalchemy.url")
_default_ini_url = "sqlite:///./workflow.db"
if not _explicit_url or _explicit_url == _default_ini_url:
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        config.set_main_option("sqlalchemy.url", env_url)
    elif not _explicit_url:
        settings = get_settings()
        config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
