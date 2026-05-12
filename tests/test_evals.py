from packages.evals.runner import evaluate


def test_eval_suite_meets_threshold():
    report = evaluate()
    assert report["score"] >= 80.0, report


def test_metric_aggregation():
    from datetime import datetime, timedelta

    from apps.api.app.schemas import (
        AgentStep,
        Citation,
        ToolCall,
        WorkflowResult,
        WorkflowRun,
        WorkflowStatus,
        WorkflowType,
    )
    from packages.evals.metrics import compute_metrics

    now = datetime.utcnow()
    runs = [
        WorkflowRun(
            id=f"run-{i}",
            organization_id="x",
            workflow_type=WorkflowType.ticket_triage,
            status=WorkflowStatus.completed if i % 2 == 0 else WorkflowStatus.waiting_for_human,
            title=f"R{i}",
            steps=[
                AgentStep(
                    name="intake",
                    status="completed",
                    summary="",
                    started_at=now,
                    completed_at=now + timedelta(seconds=i + 1),
                )
            ],
            result=WorkflowResult(
                recommendation="ok",
                summary="ok",
                confidence=0.85,
                requires_human_review=False,
                citations=[Citation(source_id="kb", title="t", excerpt="e", score=0.9)],
                tool_calls=[
                    ToolCall(
                        tool_name="ticketing.route",
                        request_id="rid",
                        status="failed" if i == 0 else "executed",
                        arguments={},
                        response_summary="",
                    )
                ],
            ),
        )
        for i in range(4)
    ]
    metrics = compute_metrics(runs, queue_backlog=2)
    assert metrics["workflow_volume"] == 4
    assert metrics["automation_rate"] == 50.0
    assert metrics["queue_backlog"] == 2
    assert metrics["citation_faithfulness"] == 100.0
    assert metrics["tool_error_rate"] == 25.0
