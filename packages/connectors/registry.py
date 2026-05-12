"""Registry mapping connector names to their adapters."""

from __future__ import annotations

from collections.abc import Iterable

from packages.connectors.approvals import ApprovalsConnector
from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorResult
from packages.connectors.crm import CRMConnector
from packages.connectors.documents import DocumentsConnector
from packages.connectors.messaging import MessagingConnector
from packages.connectors.ticketing import TicketingConnector
from packages.connectors.webhooks import WebhookConnector


class ConnectorRegistry:
    def __init__(self, connectors: Iterable[Connector] | None = None) -> None:
        self._connectors: dict[str, Connector] = {}
        for connector in connectors or []:
            self.register(connector)

    def register(self, connector: Connector) -> None:
        self._connectors[connector.name] = connector

    def get(self, name: str) -> Connector | None:
        return self._connectors.get(name)

    def names(self) -> list[str]:
        return sorted(self._connectors)

    def execute(
        self,
        tool_name: str,
        arguments: dict,
        context: ConnectorContext,
    ) -> ConnectorResult:
        connector_name, _, action_name = tool_name.partition(".")
        connector = self.get(connector_name)
        if connector is None:
            return ConnectorResult(
                status="failed",
                summary=f"No connector registered for {connector_name}",
                error="connector_not_found",
            )
        return connector.run(ConnectorAction(name=action_name, arguments=arguments), context)


_default_registry: ConnectorRegistry | None = None


def build_default_registry() -> ConnectorRegistry:
    return ConnectorRegistry(
        connectors=[
            TicketingConnector(),
            MessagingConnector(),
            CRMConnector(),
            DocumentsConnector(),
            WebhookConnector(),
            ApprovalsConnector(),
        ]
    )


def get_registry() -> ConnectorRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = build_default_registry()
    return _default_registry


def reset_registry() -> None:
    global _default_registry
    _default_registry = None


__all__ = [
    "ConnectorRegistry",
    "build_default_registry",
    "get_registry",
    "reset_registry",
]
