"""Shared pytest fixtures."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Force test-friendly environment before importing the app.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("AUTH_DEV_TOKEN", "test-token")
os.environ.setdefault("AUTH_DEFAULT_ORG", "test-org")
os.environ.setdefault("AUTH_DEFAULT_ROLE", "admin")
os.environ.setdefault("ENABLE_ASYNC_EXECUTION", "false")
os.environ.setdefault("LOG_FORMAT", "text")
os.environ.setdefault("LLM_ENABLED", "false")
# Use a permissive rate limit during the test session so unrelated tests
# don't trip the limiter; the security tests configure their own values.
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "10000")
os.environ.setdefault("RATE_LIMIT_BURST", "10000")
os.environ.setdefault("RATE_LIMIT_STRICT_PER_MINUTE", "10000")
os.environ.setdefault("CONNECTOR_BLOCK_PRIVATE_NETWORKS", "true")


@pytest.fixture(scope="session")
def temp_db_url() -> Iterator[str]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    url = f"sqlite:///{tmp.name}"
    os.environ["DATABASE_URL"] = url
    yield url
    try:
        os.unlink(tmp.name)
    except OSError:
        pass


@pytest.fixture(autouse=True)
def reset_settings(temp_db_url):
    from apps.api.app.config import reload_settings
    from apps.api.app.security.anomaly import reset_cost_spike_detector
    from apps.api.app.security.secrets_vault import reset_secrets_vault
    from packages.agents.budgets import reset_budget_tracker
    from packages.agents.llm import reset_llm_client
    from packages.connectors.security import reset_circuit_breaker, reset_idempotency_store

    reload_settings()
    reset_secrets_vault()
    reset_budget_tracker()
    reset_llm_client()
    reset_idempotency_store()
    reset_circuit_breaker()
    reset_cost_spike_detector()
    yield


@pytest.fixture
def engine(temp_db_url):
    from apps.api.app.db.models import Base
    from apps.api.app.db.session import init_engine

    eng = init_engine(temp_db_url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    return eng


@pytest.fixture
def session(engine):
    from apps.api.app.db.session import get_session_factory

    factory = get_session_factory()
    sess = factory()
    try:
        yield sess
    finally:
        sess.rollback()
        sess.close()


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-token", "X-Organization-Id": "test-org"}


@pytest.fixture
def client(engine):
    from apps.api.app.main import app
    from apps.api.app.queue import InMemoryJobQueue
    from apps.api.app.queue_factory import set_queue

    set_queue(InMemoryJobQueue())
    with TestClient(app) as test_client:
        yield test_client
