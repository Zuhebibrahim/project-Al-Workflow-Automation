"""LangGraph-style workflow graphs.

Each workflow is expressed as a small directed graph of nodes that mutate a
shared :class:`AgentState`. We use ``langgraph`` when it is available, but
fall back to a built-in lightweight executor so the platform runs in offline
or test environments without external dependencies.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from apps.api.app.schemas import (
    WorkflowRequest,
    WorkflowResult,
    WorkflowType,
)
from packages.agents import skills, tools
from packages.agents.guardrails import run_guardrails
from packages.agents.state import AgentState
from packages.rag.retriever import TenantAwareRetriever

logger = logging.getLogger(__name__)


NodeFn = Callable[[AgentState], AgentState]


@dataclass
class WorkflowGraph:
    """Minimal directed-graph runner with deterministic linear execution."""

    name: str
    nodes: list[tuple[str, NodeFn]]

    def invoke(self, state: AgentState) -> AgentState:
        for node_name, fn in self.nodes:
            try:
                state = fn(state)
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("Node %s failed", node_name)
                state.error = f"{node_name}: {exc}"
                break
        return state


# ---------------------------------------------------------------------------
# Shared nodes
# ---------------------------------------------------------------------------


def node_intake(state: AgentState) -> AgentState:
    state.normalized = state.request.model_dump(mode="json")
    # Apply input guardrails to user-supplied freeform text.
    combined = f"{state.request.title}\n{state.request.description}"
    report = run_guardrails(combined)
    state.metrics["guardrails"] = {
        "jailbreak_matched": report.jailbreak.matched,
        "jailbreak_phrases": report.jailbreak.phrases,
        "pii_redactions": report.redacted.counts,
    }
    if report.requires_review:
        state.metrics["requires_human_review_signal"] = True
    state.add_step(
        "intake",
        "Normalized workflow request and applied input guardrails (sanitize + PII + jailbreak).",
    )
    return state


def make_retrieval_node(retriever: TenantAwareRetriever | None) -> NodeFn:
    def _retrieve(state: AgentState) -> AgentState:
        if retriever is None:
            from packages.rag.knowledge_base import retrieve as legacy_retrieve

            state.citations = legacy_retrieve(
                query=f"{state.request.title} {state.request.description}",
                workflow_type=state.request.workflow_type.value,
            )
        else:
            state.citations = retriever.retrieve(
                organization_id=state.organization_id,
                role=state.role,
                query=f"{state.request.title} {state.request.description}",
                workflow_type=state.request.workflow_type.value,
            )
        state.add_step("retrieval", f"Retrieved {len(state.citations)} knowledge sources.")
        return state

    return _retrieve


def node_completion(state: AgentState) -> AgentState:
    state.add_step(
        "completion",
        "Persisted recommendation, citations, tool plan, and audit summary.",
    )
    return state


# ---------------------------------------------------------------------------
# Ticket triage graph
# ---------------------------------------------------------------------------


def node_ticket_classify(state: AgentState) -> AgentState:
    classification = skills.classify_ticket(
        state.request.description, organization_id=state.organization_id
    )
    state.metrics["classification"] = classification
    state.add_step(
        "reasoning",
        (
            f"Classified ticket as {classification['queue']} with "
            f"{classification['priority']} priority "
            f"(confidence={classification.get('confidence', 0):.2f})."
        ),
    )
    return state


def node_ticket_plan_tools(state: AgentState) -> AgentState:
    classification = state.metrics.get("classification", {})
    request = state.request
    queue = classification.get("queue", "customer_operations")
    priority = classification.get("priority", "medium")
    ticket_id = str(request.payload.get("ticket_id", f"TCK-{uuid4().hex[:6].upper()}"))
    response = (
        f"We found likely routing to {queue}. A specialist will review the cited policy context."
    )
    state.tool_calls.extend(
        [
            tools.route_ticket(ticket_id=ticket_id, queue=queue, priority=priority),
            tools.draft_ticket_response(ticket_id=ticket_id, message=response),
        ]
    )
    state.metrics["ticket_id"] = ticket_id
    state.add_step("tool_planning", "Prepared route and response tool calls behind human review.")
    return state


def node_ticket_finalize(state: AgentState) -> AgentState:
    classification = state.metrics.get("classification", {})
    queue = classification.get("queue", "customer_operations")
    priority = classification.get("priority", "medium")
    confidence = float(classification.get("confidence", 0.8))
    summary = skills.summarize_with_citations(
        state.request.title,
        state.request.description,
        state.citations,
        organization_id=state.organization_id,
    )
    state.result = WorkflowResult(
        recommendation=f"Route to {queue} as {priority} priority.",
        summary=summary,
        confidence=confidence,
        requires_human_review=(
            bool(state.metrics.get("requires_human_review_signal"))
            or skills.requires_human_review(
                confidence=confidence,
                priority=priority,
                external_action=True,
            )
        ),
        citations=state.citations,
        tool_calls=state.tool_calls,
        structured_output={
            "queue": queue,
            "priority": priority,
            "ticket_id": state.metrics.get("ticket_id"),
            "rationale": classification.get("rationale"),
            "used_llm": classification.get("used_llm", False),
        },
    )
    return state


# ---------------------------------------------------------------------------
# Document analysis graph
# ---------------------------------------------------------------------------


def node_document_extract(state: AgentState) -> AgentState:
    fields = skills.extract_document_fields(
        state.request.description, organization_id=state.organization_id
    )
    state.metrics["fields"] = fields
    state.add_step("reasoning", "Extracted structured fields and risk flags from the document.")
    return state


def node_document_finalize(state: AgentState) -> AgentState:
    fields = state.metrics.get("fields", {})
    risk_flags = fields.get("risk_flags", [])
    confidence = float(fields.get("confidence", 0.84))
    state.result = WorkflowResult(
        recommendation=(
            "Send to analyst for missing signature review before processing."
            if "missing_signature" in risk_flags
            else "Process under standard review."
        ),
        summary="Document extraction completed with risk flags and cited review standards.",
        confidence=confidence,
        requires_human_review=(
            bool(state.metrics.get("requires_human_review_signal"))
            or skills.requires_human_review(
                confidence=confidence,
                priority="medium",
                external_action=False,
                has_risk_flags=bool(risk_flags),
            )
        ),
        citations=state.citations,
        structured_output=fields,
    )
    return state


# ---------------------------------------------------------------------------
# Reporting graph
# ---------------------------------------------------------------------------


def node_reporting(state: AgentState) -> AgentState:
    metrics = {
        "automation_rate": state.request.payload.get("automation_rate", 57),
        "p95_latency_seconds": state.request.payload.get("p95_latency_seconds", 18),
        "override_rate": state.request.payload.get("override_rate", 11),
    }
    summary = skills.reporting_summary(metrics, organization_id=state.organization_id)
    state.tool_calls.append(
        tools.publish_report(channel="#ops-weekly", report_title=state.request.title)
    )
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
    return state


# ---------------------------------------------------------------------------
# Approval graph
# ---------------------------------------------------------------------------


def node_approval(state: AgentState) -> AgentState:
    decision = skills.policy_decision(
        state.request.description, organization_id=state.organization_id
    )
    request_id = str(state.request.payload.get("request_id", f"APR-{uuid4().hex[:6].upper()}"))
    state.tool_calls.append(
        tools.log_approval(request_id=request_id, recommendation=decision["recommendation"])
    )
    state.add_step("reasoning", "Compared request details against approval policy.")
    state.add_step("tool_planning", "Prepared audit log entry for the approval recommendation.")
    confidence = float(decision.get("confidence", 0.86))
    state.result = WorkflowResult(
        recommendation=decision["recommendation"],
        summary=skills.summarize_with_citations(
            state.request.title,
            state.request.description,
            state.citations,
            organization_id=state.organization_id,
        ),
        confidence=confidence,
        requires_human_review=(
            bool(decision["requires_review"])
            or bool(state.metrics.get("requires_human_review_signal"))
            or skills.requires_human_review(
                confidence=confidence,
                priority=state.request.priority,
                external_action=False,
            )
        ),
        citations=state.citations,
        tool_calls=state.tool_calls,
        structured_output={
            "request_id": request_id,
            "review_required": bool(decision["requires_review"]),
            "rationale": decision.get("rationale"),
            "used_llm": decision.get("used_llm", False),
        },
    )
    return state


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


def build_graph(
    workflow_type: WorkflowType,
    retriever: TenantAwareRetriever | None = None,
) -> WorkflowGraph:
    retrieval = make_retrieval_node(retriever)
    if workflow_type == WorkflowType.ticket_triage:
        return WorkflowGraph(
            name="ticket_triage",
            nodes=[
                ("intake", node_intake),
                ("retrieval", retrieval),
                ("classify", node_ticket_classify),
                ("plan_tools", node_ticket_plan_tools),
                ("finalize", node_ticket_finalize),
                ("completion", node_completion),
            ],
        )
    if workflow_type == WorkflowType.document_analysis:
        return WorkflowGraph(
            name="document_analysis",
            nodes=[
                ("intake", node_intake),
                ("retrieval", retrieval),
                ("extract", node_document_extract),
                ("finalize", node_document_finalize),
                ("completion", node_completion),
            ],
        )
    if workflow_type == WorkflowType.reporting:
        return WorkflowGraph(
            name="reporting",
            nodes=[
                ("intake", node_intake),
                ("retrieval", retrieval),
                ("compose_report", node_reporting),
                ("completion", node_completion),
            ],
        )
    if workflow_type == WorkflowType.approval:
        return WorkflowGraph(
            name="approval",
            nodes=[
                ("intake", node_intake),
                ("retrieval", retrieval),
                ("policy", node_approval),
                ("completion", node_completion),
            ],
        )
    raise ValueError(f"Unsupported workflow type: {workflow_type}")


def run_graph(
    request: WorkflowRequest,
    *,
    organization_id: str = "demo-org",
    role: str = "member",
    retriever: TenantAwareRetriever | None = None,
) -> AgentState:
    state = AgentState(request=request, organization_id=organization_id, role=role)
    graph = build_graph(request.workflow_type, retriever=retriever)
    return graph.invoke(state)


__all__ = ["WorkflowGraph", "build_graph", "run_graph"]
