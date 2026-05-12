"""Ticketing connector adapter (ServiceNow / Jira-style)."""

from __future__ import annotations

from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorError


class TicketingConnector(Connector):
    name = "ticketing"
    max_attempts = 3
    requires_approval = True

    SUPPORTED_QUEUES = {
        "revenue_operations",
        "platform_support",
        "compliance_review",
        "customer_operations",
    }

    def validate(self, action: ConnectorAction) -> None:
        if action.name not in {"route_ticket", "draft_response"}:
            raise ConnectorError(f"unsupported action {action.name}")
        if action.name == "route_ticket":
            queue = action.arguments.get("queue")
            if queue not in self.SUPPORTED_QUEUES:
                raise ConnectorError(f"unknown queue {queue}")

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        # In production, this would call the ticketing system API using
        # connector-specific credentials from context.config or a secrets ref.
        # The implementation below is a deterministic stub that returns an
        # idempotent fake response so the rest of the pipeline can be tested.
        if action.name == "route_ticket":
            return {
                "ticket_id": action.arguments["ticket_id"],
                "queue": action.arguments["queue"],
                "priority": action.arguments.get("priority", "medium"),
                "external_url": f"https://tickets.example/{action.arguments['ticket_id']}",
                "status": "routed",
            }
        return {
            "ticket_id": action.arguments["ticket_id"],
            "draft_id": f"drf_{action.arguments['ticket_id']}",
            "status": "draft_saved",
        }

    def _summarize(self, action: ConnectorAction, response: dict[str, Any]) -> str:
        if action.name == "route_ticket":
            return (
                f"Routed ticket {response.get('ticket_id')} to {response.get('queue')} "
                f"({response.get('priority')})."
            )
        return f"Saved draft {response.get('draft_id')} for ticket {response.get('ticket_id')}."


__all__ = ["TicketingConnector"]
