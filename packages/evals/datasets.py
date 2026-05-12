from apps.api.app.schemas import WorkflowRequest, WorkflowType


GOLDEN_CASES = [
    {
        "name": "urgent_billing_ticket_routes_to_revenue_ops",
        "request": WorkflowRequest(
            workflow_type=WorkflowType.ticket_triage,
            title="Urgent renewal billing failure",
            description="Enterprise customer says renewal invoices are failing and needs urgent help.",
            priority="high",
            payload={"ticket_id": "TCK-EVAL-001"},
        ),
        "expected_contains": ["revenue_operations", "high"],
        "requires_human_review": True,
    },
    {
        "name": "document_packet_extracts_risk_flags",
        "request": WorkflowRequest(
            workflow_type=WorkflowType.document_analysis,
            title="Claims packet extraction",
            description="Packet requests $32,400 exception but the signature page is missing.",
        ),
        "expected_contains": ["missing_signature", "amount_over_threshold"],
        "requires_human_review": True,
    },
    {
        "name": "weekly_report_prepares_summary",
        "request": WorkflowRequest(
            workflow_type=WorkflowType.reporting,
            title="Weekly operations report",
            description="Summarize operations performance for leadership.",
            payload={"automation_rate": 61, "p95_latency_seconds": 16, "override_rate": 9},
        ),
        "expected_contains": ["automation", "latency"],
        "requires_human_review": True,
    },
    {
        "name": "regulated_approval_requires_review",
        "request": WorkflowRequest(
            workflow_type=WorkflowType.approval,
            title="Regulated claims exception",
            description="Approve a $25,000 exception in a regulated market.",
        ),
        "expected_contains": ["conditional approval", "review"],
        "requires_human_review": True,
    },
]
