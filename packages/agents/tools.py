"""Enterprise tool calls produced by workflow agents.

These functions produce :class:`ToolCall` records describing planned actions.
Actual external execution happens through the connector framework in
:mod:`packages.connectors`, which adds dry-run, retry, and audit semantics on
top of these plans.
"""

from __future__ import annotations

from uuid import uuid4

from apps.api.app.schemas import ToolCall


def _tool_call(tool_name: str, arguments: dict, response_summary: str) -> ToolCall:
    return ToolCall(
        tool_name=tool_name,
        request_id=str(uuid4()),
        status="planned",
        arguments=arguments,
        response_summary=response_summary,
    )


def route_ticket(ticket_id: str, queue: str, priority: str) -> ToolCall:
    return _tool_call(
        "ticketing.route_ticket",
        {"ticket_id": ticket_id, "queue": queue, "priority": priority},
        f"Route ticket {ticket_id} to {queue} with {priority} priority after review.",
    )


def draft_ticket_response(ticket_id: str, message: str) -> ToolCall:
    return _tool_call(
        "ticketing.draft_response",
        {"ticket_id": ticket_id, "message": message},
        f"Draft response prepared for ticket {ticket_id}.",
    )


def publish_report(channel: str, report_title: str) -> ToolCall:
    return _tool_call(
        "communications.publish_report",
        {"channel": channel, "report_title": report_title},
        f"Publish report to {channel} after stakeholder approval.",
    )


def log_approval(request_id: str, recommendation: str) -> ToolCall:
    return _tool_call(
        "approvals.log_recommendation",
        {"request_id": request_id, "recommendation": recommendation},
        f"Log approval recommendation for request {request_id}.",
    )


def notify_compliance(case_id: str, channel: str, summary: str) -> ToolCall:
    return _tool_call(
        "communications.notify_compliance",
        {"case_id": case_id, "channel": channel, "summary": summary},
        f"Notify compliance team via {channel} for case {case_id}.",
    )


def open_crm_case(account: str, severity: str, summary: str) -> ToolCall:
    return _tool_call(
        "crm.open_case",
        {"account": account, "severity": severity, "summary": summary},
        f"Open CRM case for account {account} (severity={severity}).",
    )
