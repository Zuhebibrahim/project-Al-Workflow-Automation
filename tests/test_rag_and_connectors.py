from apps.api.app.schemas import KnowledgeDocumentIn
from packages.connectors import build_default_registry
from packages.connectors.base import ConnectorContext
from packages.rag.ingestion import KnowledgeIngestionService
from packages.rag.retriever import TenantAwareRetriever


def test_knowledge_ingest_and_retrieve(session):
    service = KnowledgeIngestionService(session)
    service.upsert(
        "test-org",
        KnowledgeDocumentIn(
            source_id="kb-1",
            title="Renewal Playbook",
            body=(
                "Renewals over $50k go to Revenue Operations. Coordinate with finance and "
                "compliance for regulated tenants."
            ),
            tags=["renewal", "routing"],
        ),
    )
    session.commit()
    retriever = TenantAwareRetriever(session=session)
    citations = retriever.retrieve(
        organization_id="test-org",
        query="renewal invoice routing",
        workflow_type="ticket_triage",
    )
    assert citations
    assert citations[0].source_id == "kb-1"


def test_connector_dry_run_and_execute():
    registry = build_default_registry()
    plan = registry.execute(
        "ticketing.route_ticket",
        {"ticket_id": "TCK-77", "queue": "revenue_operations", "priority": "high"},
        ConnectorContext(organization_id="test-org", actor="test", dry_run=True),
    )
    assert plan.status == "planned"

    executed = registry.execute(
        "ticketing.route_ticket",
        {"ticket_id": "TCK-77", "queue": "revenue_operations", "priority": "high"},
        ConnectorContext(organization_id="test-org", actor="test", dry_run=False),
    )
    assert executed.status == "executed"
    assert "TCK-77" in executed.summary


def test_connector_validation_failure():
    registry = build_default_registry()
    result = registry.execute(
        "ticketing.route_ticket",
        {"ticket_id": "TCK-x", "queue": "not_a_queue"},
        ConnectorContext(organization_id="test-org", actor="test"),
    )
    assert result.status == "failed"
    assert "unknown queue" in (result.error or "")
