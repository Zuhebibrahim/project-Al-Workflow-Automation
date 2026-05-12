"""Document storage connector adapter (Drive / SharePoint style)."""

from __future__ import annotations

from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorError


class DocumentsConnector(Connector):
    name = "documents"
    max_attempts = 3
    requires_approval = False

    def validate(self, action: ConnectorAction) -> None:
        if action.name not in {"fetch", "list"}:
            raise ConnectorError(f"unsupported action {action.name}")

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        if action.name == "fetch":
            return {
                "id": action.arguments.get("id", "doc_demo"),
                "title": "Claims Exception Packet",
                "text": "Customer requests $32,400 exception. Signature page missing.",
                "updated_at": "2026-04-12",
            }
        return {
            "items": [
                {"id": "doc_1", "title": "Q2 Operations Report"},
                {"id": "doc_2", "title": "Renewal Playbook"},
            ]
        }


__all__ = ["DocumentsConnector"]
