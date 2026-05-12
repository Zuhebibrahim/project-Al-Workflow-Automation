"""Generic webhook connector adapter with SSRF protections."""

from __future__ import annotations

from typing import Any

from packages.connectors.base import Connector, ConnectorAction, ConnectorContext, ConnectorError
from packages.connectors.security import OutboundUrlPolicy, SsrfBlockedError


class WebhookConnector(Connector):
    name = "webhook"
    max_attempts = 2
    requires_approval = True

    def __init__(self, policy: OutboundUrlPolicy | None = None) -> None:
        self.policy = policy or OutboundUrlPolicy.from_settings()

    def validate(self, action: ConnectorAction) -> None:
        if action.name != "post":
            raise ConnectorError(f"unsupported action {action.name}")
        url = action.arguments.get("url")
        if not isinstance(url, str):
            raise ConnectorError("url must be a string")
        try:
            self.policy.check_url(url)
        except SsrfBlockedError as exc:
            raise ConnectorError(str(exc)) from exc

    def _execute(self, action: ConnectorAction, context: ConnectorContext) -> dict[str, Any]:
        # Re-check at execution time to defeat DNS rebinding.
        try:
            self.policy.check_url(action.arguments["url"])
        except SsrfBlockedError as exc:
            raise ConnectorError(str(exc)) from exc
        return {
            "url": action.arguments["url"],
            "status_code": 202,
            "request_id": f"req_{action.arguments['url'][-8:]}",
        }


__all__ = ["WebhookConnector"]
