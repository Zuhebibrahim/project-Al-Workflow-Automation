from apps.api.app.schemas import WorkflowRequest, WorkflowType
from packages.agents.workflows import run_workflow


def test_ticket_triage_routes_billing_high_priority():
    request = WorkflowRequest(
        workflow_type=WorkflowType.ticket_triage,
        title="Renewal billing failure",
        description="Urgent renewal invoice failed.",
        priority="high",
    )
    state = run_workflow(request)
    assert state.result is not None
    assert state.result.structured_output["queue"] == "revenue_operations"
    assert state.result.requires_human_review is True


def test_document_analysis_extracts_risk_flags():
    request = WorkflowRequest(
        workflow_type=WorkflowType.document_analysis,
        title="Packet",
        description="Requested $32,400 exception with missing signature page.",
    )
    state = run_workflow(request)
    assert state.result is not None
    flags = state.result.structured_output.get("risk_flags", [])
    assert "missing_signature" in flags
    assert state.result.requires_human_review


def test_approval_under_standard_policy():
    request = WorkflowRequest(
        workflow_type=WorkflowType.approval,
        title="Standard approval",
        description="Approve a $4,000 service credit for a long-standing customer.",
    )
    state = run_workflow(request)
    assert state.result is not None
    assert state.result.requires_human_review is False
