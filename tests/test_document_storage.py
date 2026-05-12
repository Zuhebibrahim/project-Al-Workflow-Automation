"""Tests for the SSE-KMS-backed S3DocumentStore.

We use moto's S3 mock to exercise the real boto3 client path without
touching AWS. KMS is verified via a stub that captures the ``put_object``
call so we can assert the SSE headers without standing up KMS too.
"""

from __future__ import annotations

import pytest

from apps.api.app.config import reload_settings
from apps.api.app.schemas import KnowledgeDocumentIn
from packages.rag.ingestion import KnowledgeIngestionService
from packages.rag.storage import S3DocumentStore, reset_document_store


pytest.importorskip("moto")


@pytest.fixture
def s3_bucket(monkeypatch):
    """Provision a mock S3 bucket and point the settings at it."""

    from moto import mock_aws
    import boto3

    monkeypatch.setenv("S3_DOCUMENTS_BUCKET", "test-bucket")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.delenv("S3_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("S3_KMS_KEY_ID", raising=False)
    reload_settings()
    reset_document_store()
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="test-bucket")
        yield client
    reset_document_store()


def test_document_store_no_op_without_bucket(monkeypatch):
    monkeypatch.delenv("S3_DOCUMENTS_BUCKET", raising=False)
    reload_settings()
    reset_document_store()
    store = S3DocumentStore()
    result = store.put("org", "doc1", b"hello")
    assert result.uri is None
    assert result.encrypted is False


def test_document_store_uploads_with_sse_aes(s3_bucket):
    store = S3DocumentStore()
    result = store.put("acme", "policy-1", "lorem ipsum dolor")
    assert result.uri == "s3://test-bucket/documents/acme/policy-1.txt"
    head = s3_bucket.head_object(Bucket="test-bucket", Key="documents/acme/policy-1.txt")
    # No KMS key configured => AES256 fallback.
    assert head["ServerSideEncryption"] == "AES256"


def test_document_store_uses_sse_kms_when_key_configured(monkeypatch, s3_bucket):
    monkeypatch.setenv("S3_KMS_KEY_ID", "alias/workflow/data")
    reload_settings()
    reset_document_store()
    captured: list[dict] = []

    class _Capturing:
        def put_object(self, **kwargs):
            captured.append(kwargs)
            return {}

    store = S3DocumentStore()
    store._client = _Capturing()
    result = store.put("acme", "policy-2", "secret")
    assert result.encrypted is True
    assert captured[0]["ServerSideEncryption"] == "aws:kms"
    assert captured[0]["SSEKMSKeyId"] == "alias/workflow/data"
    assert result.uri == "s3://test-bucket/documents/acme/policy-2.txt"


def test_ingestion_writes_raw_uri_when_bucket_configured(s3_bucket, session):
    service = KnowledgeIngestionService(session)
    doc = service.upsert(
        "test-org",
        KnowledgeDocumentIn(
            source_id="claims-policy",
            title="Claims policy",
            body="The policy is to escalate over $25,000.",
            tags=["policy"],
            acl_roles=["member"],
        ),
    )
    assert doc.source_id == "claims-policy"
    # The DB row must carry the s3:// uri so we can re-fetch later.
    from apps.api.app.db.models import KnowledgeDocumentModel

    row = session.get(KnowledgeDocumentModel, doc.id)
    assert row is not None
    assert row.raw_uri == "s3://test-bucket/documents/test-org/claims-policy.txt"

    # And the uploaded bytes equal the body that was ingested.
    obj = s3_bucket.get_object(Bucket="test-bucket", Key="documents/test-org/claims-policy.txt")
    assert obj["Body"].read().decode("utf-8") == "The policy is to escalate over $25,000."
