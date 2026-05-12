"""S3-backed raw document store with SSE-KMS encryption.

When ``s3_documents_bucket`` is configured, ingestion uploads the raw
bytes of each document to S3 with ``ServerSideEncryption=aws:kms`` and the
configured CMK. The returned URI is written to
``knowledge_documents.raw_uri`` so the platform retains a reference even
when the in-DB ``body`` is later truncated.

The store degrades gracefully:
- ``put`` returns ``None`` when no bucket is configured (local dev / unit
  tests). Callers must tolerate that.
- ``put`` returns ``None`` when ``boto3`` is not installed, with a
  warning. We treat this as "best effort upload" because the canonical
  text body still persists in Postgres.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from apps.api.app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_SAFE_KEY = re.compile(r"[^A-Za-z0-9._/-]")


def _safe(part: str) -> str:
    return _SAFE_KEY.sub("_", part)[:200]


@dataclass
class UploadResult:
    uri: str | None
    encrypted: bool


class S3DocumentStore:
    """Tiny wrapper over ``s3.put_object`` that forces SSE-KMS.

    The class is instantiated lazily via :func:`get_document_store` so
    tests can monkeypatch ``boto3`` (or use ``moto``) freely.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = None

    @property
    def enabled(self) -> bool:
        return bool(self._settings.s3_documents_bucket)

    @property
    def bucket(self) -> str | None:
        return self._settings.s3_documents_bucket

    def _build_client(self):
        try:
            import boto3  # type: ignore
        except ImportError:  # pragma: no cover - optional dep
            logger.warning(
                "boto3 not installed; S3DocumentStore.put() will be a no-op."
            )
            return None
        kwargs: dict = {}
        if self._settings.s3_region:
            kwargs["region_name"] = self._settings.s3_region
        if self._settings.s3_endpoint_url:
            kwargs["endpoint_url"] = self._settings.s3_endpoint_url
        return boto3.client("s3", **kwargs)

    def _get_client(self):
        if self._client is None:
            self._client = self._build_client()
        return self._client

    def put(self, organization_id: str, source_id: str, body: bytes | str) -> UploadResult:
        """Upload the raw document bytes and return an ``s3://`` URI.

        Returns ``UploadResult(uri=None, encrypted=False)`` if S3 is not
        configured or boto3 is unavailable, so callers can stay agnostic
        about deployment topology.
        """

        if not self.enabled:
            return UploadResult(uri=None, encrypted=False)
        client = self._get_client()
        if client is None:
            return UploadResult(uri=None, encrypted=False)

        payload = body.encode("utf-8") if isinstance(body, str) else body
        key = f"documents/{_safe(organization_id)}/{_safe(source_id)}.txt"
        put_args = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": payload,
            "ContentType": "text/plain; charset=utf-8",
        }
        if self._settings.s3_kms_key_id:
            put_args["ServerSideEncryption"] = "aws:kms"
            put_args["SSEKMSKeyId"] = self._settings.s3_kms_key_id
        else:
            # Even without a CMK, force SSE so an object can never sit
            # unencrypted in the bucket (matches the Terraform default).
            put_args["ServerSideEncryption"] = "AES256"

        try:
            client.put_object(**put_args)
        except Exception as exc:  # pragma: no cover - exercised via stub
            logger.warning("S3 put_object failed for %s/%s: %s", organization_id, source_id, exc)
            return UploadResult(uri=None, encrypted=False)

        return UploadResult(
            uri=f"s3://{self.bucket}/{key}",
            encrypted=put_args.get("ServerSideEncryption") == "aws:kms",
        )


_store: S3DocumentStore | None = None


def get_document_store() -> S3DocumentStore:
    global _store
    if _store is None:
        _store = S3DocumentStore()
    return _store


def reset_document_store() -> None:
    """Reset the singleton so tests can swap in a fake client."""

    global _store
    _store = None


__all__ = [
    "S3DocumentStore",
    "UploadResult",
    "get_document_store",
    "reset_document_store",
]
