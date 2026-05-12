"""Compute platform reliability and quality metrics from real workflow data."""

from __future__ import annotations

from collections.abc import Iterable
from math import ceil

from apps.api.app.schemas import WorkflowRun, WorkflowStatus


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    sorted_values = sorted(values)
    index = max(0, min(len(sorted_values) - 1, ceil((pct / 100.0) * len(sorted_values)) - 1))
    return float(sorted_values[index])


def _run_duration_seconds(run: WorkflowRun) -> float | None:
    if not run.steps:
        return None
    finished = max((step.completed_at or step.started_at for step in run.steps), default=None)
    started = min((step.started_at for step in run.steps), default=None)
    if not started or not finished:
        return None
    return max((finished - started).total_seconds(), 0.0)


def _tool_error_rate(runs: Iterable[WorkflowRun]) -> float:
    total = 0
    errors = 0
    for run in runs:
        if not run.result:
            continue
        for call in run.result.tool_calls:
            total += 1
            if call.status in {"failed", "error"}:
                errors += 1
    if total == 0:
        return 0.0
    return round((errors / total) * 100, 2)


def _citation_faithfulness(runs: Iterable[WorkflowRun]) -> float:
    runs_with_result = [run for run in runs if run.result is not None]
    if not runs_with_result:
        return 0.0
    grounded = sum(1 for run in runs_with_result if run.result and run.result.citations)
    return round((grounded / len(runs_with_result)) * 100, 2)


def compute_metrics(runs: list[WorkflowRun], queue_backlog: int = 0) -> dict[str, float | int]:
    total = len(runs)
    completed = sum(1 for run in runs if run.status == WorkflowStatus.completed)
    waiting = sum(1 for run in runs if run.status == WorkflowStatus.waiting_for_human)
    failed = sum(1 for run in runs if run.status == WorkflowStatus.failed)
    confidences = [run.result.confidence for run in runs if run.result]
    durations = [d for d in (_run_duration_seconds(r) for r in runs) if d is not None]

    automation_rate = round((completed / total) * 100, 2) if total else 0.0
    human_review_rate = round((waiting / total) * 100, 2) if total else 0.0
    failure_rate = round((failed / total) * 100, 2) if total else 0.0
    avg_confidence = round(sum(confidences) / len(confidences) * 100, 2) if confidences else 0.0
    p95 = round(_percentile(durations, 95), 2)
    avg_latency = round(sum(durations) / len(durations), 2) if durations else 0.0

    return {
        "workflow_volume": total,
        "automation_rate": automation_rate,
        "human_review_rate": human_review_rate,
        "failure_rate": failure_rate,
        "p95_latency_seconds": p95,
        "avg_latency_seconds": avg_latency,
        "citation_faithfulness": _citation_faithfulness(runs),
        "tool_error_rate": _tool_error_rate(runs),
        "eval_score": avg_confidence,
        "queue_backlog": queue_backlog,
    }


def demo_metrics(runs: list[WorkflowRun]) -> dict[str, float | int]:
    """Backwards-compatible alias for older call sites."""

    return compute_metrics(runs)


__all__ = ["compute_metrics", "demo_metrics"]
