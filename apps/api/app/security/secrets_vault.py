"""Fernet-backed secrets vault for connector credentials.

Production deployments must set ``SECRETS_MASTER_KEY`` to a 32-byte
url-safe base64 string (the format Fernet expects). In local/test mode, we
derive a deterministic key from the auth dev token so the vault still works
without configuration. The encrypted payload is stored as a single JSON
string of the form ``{"__vault__": "<ciphertext>"}`` so callers can detect
whether a row was encrypted with the vault or contains legacy plaintext.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any

from apps.api.app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_VAULT_MARKER = "__vault__"


def _derive_dev_key(seed: str) -> bytes:
    """Deterministic key for local/test envs only."""

    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class SecretsVault:
    """Encrypt and decrypt small JSON payloads with Fernet."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._fernet = self._build_fernet()

    def _build_fernet(self):
        try:
            from cryptography.fernet import Fernet
        except ImportError:  # pragma: no cover - dependency must be installed
            logger.warning(
                "cryptography not installed; secrets vault will pass-through plaintext"
            )
            return None

        master_key = self._settings.secrets_master_key
        if not master_key:
            if self._settings.is_production:
                raise RuntimeError(
                    "SECRETS_MASTER_KEY is required in production for the secrets vault"
                )
            # Derive a deterministic key for dev/test so tests are reproducible.
            seed = self._settings.auth_dev_token or "local-dev-vault"
            master_key = _derive_dev_key(seed).decode("utf-8")
        try:
            return Fernet(master_key.encode("utf-8") if isinstance(master_key, str) else master_key)
        except Exception as exc:  # pragma: no cover - misconfigured key
            raise RuntimeError(
                "SECRETS_MASTER_KEY must be a valid url-safe base64 32-byte Fernet key"
            ) from exc

    # -- API --------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._fernet is not None

    def encrypt(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        if payload is None:
            return {}
        if not self._fernet:
            return payload
        token = self._fernet.encrypt(json.dumps(payload, sort_keys=True).encode("utf-8"))
        return {_VAULT_MARKER: token.decode("utf-8")}

    def decrypt(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        if not payload:
            return {}
        if _VAULT_MARKER not in payload:
            return payload  # legacy / dev plaintext
        if not self._fernet:
            return {}
        token = payload[_VAULT_MARKER]
        try:
            decrypted = self._fernet.decrypt(token.encode("utf-8"))
            return json.loads(decrypted.decode("utf-8"))
        except Exception as exc:  # pragma: no cover - corrupt or rotated
            logger.warning("Secrets vault decrypt failed: %s", exc)
            return {}

    def is_encrypted(self, payload: dict[str, Any] | None) -> bool:
        return bool(payload and _VAULT_MARKER in payload)

    def public_view(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        """Return a redacted representation safe to send to API clients."""

        if not payload:
            return {}
        if _VAULT_MARKER in payload:
            return {"__encrypted__": True}
        # Mask any keys that look like secrets in legacy / plaintext configs.
        masked: dict[str, Any] = {}
        for key, value in payload.items():
            if any(token in key.lower() for token in ("secret", "token", "password", "key")):
                masked[key] = "***"
            else:
                masked[key] = value
        return masked


_vault: SecretsVault | None = None


def get_secrets_vault() -> SecretsVault:
    global _vault
    if _vault is None:
        _vault = SecretsVault()
    return _vault


def reset_secrets_vault() -> None:
    """Used by tests to pick up changes to settings."""

    global _vault
    _vault = None


__all__ = ["SecretsVault", "get_secrets_vault", "reset_secrets_vault"]
