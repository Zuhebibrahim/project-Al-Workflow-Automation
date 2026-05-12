"""Secrets vault tests."""

from __future__ import annotations

import json

from apps.api.app.security.secrets_vault import SecretsVault, reset_secrets_vault


def test_vault_roundtrip(monkeypatch):
    reset_secrets_vault()
    vault = SecretsVault()
    payload = {"api_token": "wp_super_secret", "host": "example.com"}
    encrypted = vault.encrypt(payload)
    assert "__vault__" in encrypted
    assert "wp_super_secret" not in json.dumps(encrypted)
    decrypted = vault.decrypt(encrypted)
    assert decrypted == payload


def test_vault_public_view_redacts_legacy_plaintext():
    vault = SecretsVault()
    public = vault.public_view({"api_token": "abc123", "host": "example.com"})
    assert public["api_token"] == "***"
    assert public["host"] == "example.com"


def test_vault_public_view_hides_encrypted_payload():
    vault = SecretsVault()
    encrypted = vault.encrypt({"api_token": "secret-value"})
    public = vault.public_view(encrypted)
    assert public == {"__encrypted__": True}


def test_vault_handles_empty_payload():
    vault = SecretsVault()
    assert vault.encrypt(None) == {}
    assert vault.encrypt({}) == {} or vault.is_encrypted(vault.encrypt({}))
    assert vault.decrypt(None) == {}
    assert vault.decrypt({}) == {}


def test_connector_config_persists_encrypted(client, auth_headers, session):
    response = client.put(
        "/connectors/configs",
        json={
            "connector": "webhook",
            "enabled": True,
            "config": {"api_token": "wp_super_secret"},
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["config"] == {"__encrypted__": True}

    # The raw DB row must not contain the plaintext token.
    from sqlalchemy import select

    from apps.api.app.db.models import ConnectorConfigModel
    from apps.api.app.db.session import get_session_factory

    sess = get_session_factory()()
    try:
        row = sess.scalars(
            select(ConnectorConfigModel).where(ConnectorConfigModel.connector == "webhook")
        ).first()
    finally:
        sess.close()
    assert row is not None
    raw = json.dumps(row.config)
    assert "wp_super_secret" not in raw
    assert "__vault__" in raw
