"""Messaging connector adapter (Slack / Teams style)."""

from __future__ import annotations

from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorError


class MessagingConnector(Connector):
    name = "messaging"
    max_attempts = 2
    requires_approval = True

    def validate(self, action: ConnectorAction) -> None:
        if action.name not in {"publish_report", "notify"}:
            raise ConnectorError(f"unsupported action {action.name}")
        if not action.arguments.get("channel"):
            raise ConnectorError("channel is required")

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        return {
            "channel": action.arguments["channel"],
            "title": action.arguments.get("report_title") or action.arguments.get("summary"),
            "permalink": f"https://messaging.example/{action.arguments['channel']}/1",
            "status": "sent",
        }

    def _summarize(self, action: ConnectorAction, response: dict[str, Any]) -> str:
        return f"Posted to {response.get('channel')} ({response.get('title')})."


__all__ = ["MessagingConnector"]
