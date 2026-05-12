from uuid import uuid4

from apps.api.app.schemas import WorkflowRequest, WorkflowResult, WorkflowType
from packages.agents import skills, tools
from packages.agents.state import AgentState
from packages.rag.knowledge_base import retrieve


def run_workflow(request: WorkflowRequest) -> AgentState:
    state = AgentState(request=request)
    state.add_step("intake", "Normalized workflow request into shared agent state.")
    state.citations = retrieve(
        query=f"{request.title} {request.description}",
        workflow_type=request.workflow_type.value,
    )
    state.add_step("retrieval", f"Retrieved {len(state.citations)} knowledge sources.")

    if request.workflow_type == WorkflowType.ticket_triage:
        _run_ticket_triage(state)
    elif request.workflow_type == WorkflowType.document_analysis:
        _run_document_analysis(state)
    elif request.workflow_type == WorkflowType.reporting:
        _run_reporting(state)
    elif request.workflow_type == WorkflowType.approval:
        _run_approval(state)
    else:
        raise ValueError(f"Unsupported workflow type: {request.workflow_type}")

    state.add_step("completion", "Persisted recommendation, citations, tool plan, and audit summary.")
    return state


def _run_ticket_triage(state: AgentState) -> None:
    request = state.request
    queue, priority = skills.classify_ticket(request.description)
    confidence = 0.88 if priority != "high" else 0.8
    ticket_id = str(request.payload.get("ticket_id", f"TCK-{uuid4().hex[:6].upper()}"))
    summary = skills.summarize_with_citations(request.title, request.description, state.citations)
    response = f"We found likely routing to {queue}. A specialist will review the cited policy context."

    state.tool_calls.extend(
        [
            tools.route_ticket(ticket_id=ticket_id, queue=queue, priority=priority),
            tools.draft_ticket_response(ticket_id=ticket_id, message=response),
        ]
    )
    state.add_step("reasoning", f"Classified ticket as {queue} with {priority} priority.")
    state.add_step("tool_planning", "Prepared route and response tool calls behind human review.")
    state.result = WorkflowResult(
        recommendation=f"Route to {queue} as {priority} priority.",
        summary=summary,
        confidence=confidence,
        requires_human_review=skills.requires_human_review(confidence, priority, external_action=True),
        citations=state.citations,
        tool_calls=state.tool_calls,
        structured_output={"queue": queue, "priority": priority, "ticket_id": ticket_id},
    )


def _run_document_analysis(state: AgentState) -> None:
    fields = skills.extract_document_fields(state.request.description)
    confidence = 0.84
    state.add_step("reasoning", "Extracted structured fields and risk flags from the document.")
    state.result = WorkflowResult(
        recommendation="Send to analyst for missing signature review before processing.",
        summary="Document extraction completed with two risk flags and cited review standards.",
        confidence=confidence,
        requires_human_review=True,
        citations=state.citations,
        structured_output=fields,
    )


def _run_reporting(state: AgentState) -> None:
    metrics = {
        "automation_rate": state.request.payload.get("automation_rate", 57),
        "p95_latency_seconds": state.request.payload.get("p95_latency_seconds", 18),
        "override_rate": state.request.payload.get("override_rate", 11),
    }
    summary = skills.reporting_summary(metrics)
    state.tool_calls.append(tools.publish_report(channel="#ops-weekly", report_title=state.request.title))
    state.add_step("reasoning", "Generated executive reporting narrative from workflow metrics.")
    state.add_step("tool_planning", "Prepared report publication as a review-gated tool call.")
    state.result = WorkflowResult(
        recommendation="Publish weekly summary after operations lead review.",
        summary=summary,
        confidence=0.9,
        requires_human_review=True,
        citations=state.citations,
        tool_calls=state.tool_calls,
        structured_output=metrics,
    )


def _run_approval(state: AgentState) -> None:
    recommendation, review_required = skills.policy_decision(state.request.description)
    request_id = str(state.request.payload.get("request_id", f"APR-{uuid4().hex[:6].upper()}"))
    state.tool_calls.append(tools.log_approval(request_id=request_id, recommendation=recommendation))
    state.add_step("reasoning", "Compared request details against approval policy.")
    state.add_step("tool_planning", "Prepared audit log entry for the approval recommendation.")
    state.result = WorkflowResult(
        recommendation=recommendation,
        summary=skills.summarize_with_citations(
            state.request.title, state.request.description, state.citations
        ),
        confidence=0.86,
        requires_human_review=review_required,
        citations=state.citations,
        tool_calls=state.tool_calls,
        structured_output={"request_id": request_id, "review_required": review_required},
    )
