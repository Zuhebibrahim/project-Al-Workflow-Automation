"""CRM connector adapter (Salesforce-style)."""

from __future__ import annotations

from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorError


class CRMConnector(Connector):
    name = "crm"
    max_attempts = 3
    requires_approval = False

    def validate(self, action: ConnectorAction) -> None:
        if action.name not in {"lookup_account", "open_case"}:
            raise ConnectorError(f"unsupported action {action.name}")
        if not action.arguments.get("account"):
            raise ConnectorError("account is required")

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        if action.name == "lookup_account":
            return {
                "account": action.arguments["account"],
                "tier": "enterprise",
                "open_tickets": 3,
                "csm": "river@example.com",
            }
        return {
            "case_id": f"case_{action.arguments['account']}",
            "severity": action.arguments.get("severity", "medium"),
            "status": "open",
        }

    def _summarize(self, action: ConnectorAction, response: dict[str, Any]) -> str:
        if action.name == "lookup_account":
            return f"Account {response.get('account')} tier={response.get('tier')}."
        return f"Opened CRM case {response.get('case_id')}."


__all__ = ["CRMConnector"]
