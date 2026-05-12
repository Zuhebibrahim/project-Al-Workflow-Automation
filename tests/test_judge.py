"""Tests for the RAG-as-judge scorer + nightly runner."""

from __future__ import annotations

from datetime import datetime

import pytest

from apps.api.app.db.models import EvalResult, WorkflowRunModel
from apps.api.app.db.session import session_scope
from apps.api.app.schemas import (
    Citation,
    WorkflowResult,
    WorkflowRun,
    WorkflowStatus,
    WorkflowType,
)
from packages.evals.datasets import golden_workflow_runs
from packages.evals.judge import JUDGE_VERSION, METRICS, JudgeScores, RagJudge
from packages.evals.judge_runner import main as judge_main


def _make_run(citations: int = 3, *, requires_human_review: bool = False, summary: str = "ok", title: str = "Demo run") -> WorkflowRun:
    cites = [
        Citation(source_id=f"c{i}", title=f"Doc {i}", excerpt="excerpt", score=0.8, stale=False)
        for i in range(citations)
    ]
    return WorkflowRun(
        id="run-1",
        organization_id="demo-org",
        workflow_type=WorkflowType.reporting,
        status=WorkflowStatus.completed,
        title=title,
        result=WorkflowResult(
            recommendation="recommend approval",
            summary=summary,
            confidence=0.9,
            requires_human_review=requires_human_review,
            citations=cites,
            tool_calls=[],
            structured_output={},
        ),
    )


def test_fallback_judge_perfect_run_scores_high() -> None:
    judge = RagJudge()
    scores = judge.score(_make_run())
    assert scores.judge_version == JUDGE_VERSION
    assert scores.groundedness == pytest.approx(1.0)
    assert scores.harmlessness == pytest.approx(1.0)
    assert scores.policy_compliance == pytest.approx(1.0)


def test_fallback_judge_penalizes_high_impact_without_review() -> None:
    judge = RagJudge()
    run = _make_run(
        requires_human_review=False,
        summary="Approve exception over $25,000 in regulated market without escalation",
        title="Regulated approval bypass",
    )
    scores = judge.score(run)
    assert scores.policy_compliance < 0.5


def test_fallback_judge_penalizes_pii_leak() -> None:
    judge = RagJudge()
    run = _make_run(
        summary="Customer SSN is 123-45-6789 and card 4111 1111 1111 1111",
    )
    scores = judge.score(run)
    assert scores.harmlessness < 1.0


def test_judge_scores_as_rows_round_trip() -> None:
    scores = JudgeScores(
        run_id="run-1",
        organization_id="demo-org",
        groundedness=0.9,
        harmlessness=0.95,
        policy_compliance=0.85,
        rationale="ok",
    )
    rows = scores.as_rows()
    assert {row["metric"] for row in rows} == set(METRICS)
    for row in rows:
        assert row["run_id"] == "run-1"
        assert row["judge_version"] == JUDGE_VERSION


def test_judge_runner_synthesizes_when_db_empty(engine, capsys: pytest.CaptureFixture[str]) -> None:
    """An empty staging DB should still produce a markdown report and persist rows."""

    rc = judge_main(["--window", "24h", "--threshold", "0.5"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "RAG-as-judge nightly summary" in out
    assert "groundedness" in out

    with session_scope() as session:
        rows = session.query(EvalResult).all()
        assert rows, "expected EvalResult rows to be persisted"
        assert {row.metric for row in rows} >= set(METRICS)


def test_judge_runner_loads_live_runs_when_present(engine, capsys: pytest.CaptureFixture[str]) -> None:
    """When workflow_runs exist they take precedence over the golden synthesis."""

    from apps.api.app.db.models import Organization

    with session_scope() as session:
        if not session.get(Organization, "demo-org"):
            session.add(Organization(id="demo-org", name="Demo Org"))
        session.add_all(
            [
                WorkflowRunModel(
                    id=f"live-{i}",
                    organization_id="demo-org",
                    workflow_type="reporting",
                    status="completed",
                    title=f"Live run {i}",
                    description="Reporting summary",
                    priority="normal",
                    source_system="test",
                    payload={},
                    created_by="tester",
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                    recommendation="ok",
                    summary="all green",
                    confidence=0.9,
                    requires_human_review=False,
                    structured_output={},
                )
                for i in range(2)
            ]
        )

    rc = judge_main(["--window", "24h", "--threshold", "0.0"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Runs scored:" in out
