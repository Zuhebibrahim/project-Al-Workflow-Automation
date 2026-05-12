"""Public workflow entry points.

The runtime is implemented as graph-of-nodes in :mod:`packages.agents.graphs`.
This module preserves the legacy ``run_workflow`` signature so existing API
routes and eval runners continue to work while the new graph runtime is the
canonical execution path.
"""

from __future__ import annotations

from apps.api.app.schemas import WorkflowRequest
from packages.agents.graphs import run_graph
from packages.agents.state import AgentState
from packages.rag.retriever import TenantAwareRetriever


def run_workflow(
    request: WorkflowRequest,
    *,
    organization_id: str | None = None,
    role: str = "member",
    retriever: TenantAwareRetriever | None = None,
) -> AgentState:
    """Execute the workflow graph for ``request`` and return the agent state."""

    org = organization_id or request.organization_id or "demo-org"
    return run_graph(request, organization_id=org, role=role, retriever=retriever)


__all__ = ["run_workflow"]
