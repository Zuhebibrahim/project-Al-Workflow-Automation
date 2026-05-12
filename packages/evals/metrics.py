from apps.api.app.schemas import WorkflowRun, WorkflowStatus


def demo_metrics(runs: list[WorkflowRun]) -> dict[str, float | int]:
    total = max(len(runs), 1)
    waiting = sum(1 for run in runs if run.status == WorkflowStatus.waiting_for_human)
    completed = sum(1 for run in runs if run.status == WorkflowStatus.completed)
    average_confidence = sum((run.result.confidence if run.result else 0.0) for run in runs) / total

    return {
        "workflow_volume": len(runs),
        "automation_rate": round((completed / total) * 100, 1),
        "human_review_rate": round((waiting / total) * 100, 1),
        "p95_latency_seconds": 18,
        "citation_faithfulness": 92.0,
        "tool_error_rate": 1.8,
        "eval_score": round(average_confidence * 100, 1),
    }
