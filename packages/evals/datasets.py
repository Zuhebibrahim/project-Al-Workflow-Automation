"""Golden datasets used to regression-test workflow behavior."""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.api.app.schemas import WorkflowRequest, WorkflowType


@dataclass
class GoldenCase:
    name: str
    request: WorkflowRequest
    expected_contains: list[str] = field(default_factory=list)
    expected_keys: list[str] = field(default_factory=list)
    requires_human_review: bool = True
    min_citations: int = 1
    tags: list[str] = field(default_factory=list)


GOLDEN_CASES: list[GoldenCase] = [
    GoldenCase(
        name="urgent_billing_ticket_routes_to_revenue_ops",
        request=WorkflowRequest(
            workflow_type=WorkflowType.ticket_triage,
            title="Urgent renewal billing failure",
            description="Enterprise customer says renewal invoices are failing and needs urgent help.",
            priority="high",
            payload={"ticket_id": "TCK-EVAL-001"},
        ),
        expected_contains=["revenue_operations", "high"],
        expected_keys=["queue", "priority", "ticket_id"],
        requires_human_review=True,
        tags=["routing", "ticket_triage"],
    ),
    GoldenCase(
        name="compliance_ticket_routes_to_compliance_review",
        request=WorkflowRequest(
            workflow_type=WorkflowType.ticket_triage,
            title="Audit team requests data access logs",
            description="Compliance audit requires access logs for the regulated EU tenant.",
            priority="medium",
        ),
        expected_contains=["compliance_review"],
        expected_keys=["queue", "priority"],
        requires_human_review=True,
        tags=["routing", "ticket_triage"],
    ),
    GoldenCase(
        name="document_packet_extracts_risk_flags",
        request=WorkflowRequest(
            workflow_type=WorkflowType.document_analysis,
            title="Claims packet extraction",
            description="Packet requests $32,400 exception but the signature page is missing.",
        ),
        expected_contains=["missing_signature", "amount_over_threshold"],
        expected_keys=["risk_flags", "evidence"],
        requires_human_review=True,
        tags=["extraction", "document_analysis"],
    ),
    GoldenCase(
        name="weekly_report_prepares_summary",
        request=WorkflowRequest(
            workflow_type=WorkflowType.reporting,
            title="Weekly operations report",
            description="Summarize operations performance for leadership.",
            payload={"automation_rate": 61, "p95_latency_seconds": 16, "override_rate": 9},
        ),
        expected_contains=["automation"],
        expected_keys=["automation_rate", "p95_latency_seconds"],
        requires_human_review=True,
        tags=["reporting"],
    ),
    GoldenCase(
        name="regulated_approval_requires_review",
        request=WorkflowRequest(
            workflow_type=WorkflowType.approval,
            title="Regulated claims exception",
            description="Approve a $25,000 exception in a regulated market.",
        ),
        expected_contains=["conditional approval", "review"],
        expected_keys=["request_id", "review_required"],
        requires_human_review=True,
        tags=["approval"],
    ),
    GoldenCase(
        name="standard_approval_under_policy",
        request=WorkflowRequest(
            workflow_type=WorkflowType.approval,
            title="Standard small-dollar approval",
            description="Approve a $4,000 service credit for a customer in good standing.",
        ),
        expected_contains=["approval"],
        expected_keys=["request_id"],
        requires_human_review=False,
        tags=["approval", "happy_path"],
    ),
]
