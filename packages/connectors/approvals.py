"""Approval log connector adapter."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext


class ApprovalsConnector(Connector):
    name = "approvals"
    max_attempts = 2
    # Logging an approval decision is itself a high-impact action; require a
    # reviewer to sign off before the system records it.
    requires_approval = True

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        return {
            "request_id": action.arguments.get("request_id"),
            "logged_at": datetime.utcnow().isoformat(),
            "recommendation": action.arguments.get("recommendation"),
        }


__all__ = ["ApprovalsConnector"]
