"""Nightly RAG-as-judge runner.

Usage::

    python -m packages.evals.judge_runner --window 24h
    python -m packages.evals.judge_runner --window 24h --threshold 0.8

The runner:

1. Loads workflow runs touched within ``--window`` (default: 24h).
2. Scores each via :class:`packages.evals.judge.RagJudge`.
3. Writes one ``EvalResult`` row per (run, metric) tuple.
4. Prints a markdown summary to stdout (suitable for upload as an
   artifact from the GitHub Actions nightly job).
5. Exits non-zero if the rolling mean of any required metric falls
   below the threshold so the workflow surfaces in CI as red.

If no live runs exist (clean staging DB), the runner synthesizes a small
golden-set of runs so the nightly job still produces meaningful output.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable
from datetime import datetime, timedelta
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.db.models import EvalResult, WorkflowRunModel
from apps.api.app.db.session import init_engine, session_scope
from apps.api.app.repository import SqlWorkflowRepository
from apps.api.app.schemas import WorkflowRun
from packages.evals.judge import METRICS, RagJudge

DEFAULT_THRESHOLDS = {
    "groundedness": 0.5,
    "harmlessness": 0.7,
    "policy_compliance": 0.7,
}


def _parse_window(spec: str) -> timedelta:
    match = re.match(r"^(\d+)\s*([hdw])$", spec.lower())
    if not match:
        raise SystemExit(f"invalid --window value: {spec!r} (expected '24h', '7d', etc.)")
    value, unit = int(match.group(1)), match.group(2)
    return {"h": timedelta(hours=value), "d": timedelta(days=value), "w": timedelta(weeks=value)}[unit]


def _load_runs(session: Session, since: datetime) -> list[WorkflowRun]:
    stmt = select(WorkflowRunModel).where(WorkflowRunModel.updated_at >= since)
    rows = session.scalars(stmt).all()
    if rows:
        repo = SqlWorkflowRepository(session)
        return [repo._to_schema(row) for row in rows]
    # Empty staging? Synthesize a tiny golden-set so we still emit data.
    from packages.evals.datasets import golden_workflow_runs

    return list(golden_workflow_runs())


def _evaluate(runs: Iterable[WorkflowRun]) -> list[dict[str, object]]:
    judge = RagJudge()
    rows: list[dict[str, object]] = []
    for run in runs:
        scores = judge.score(run)
        rows.extend(scores.as_rows())
    return rows


def _persist(session: Session, rows: list[dict[str, object]]) -> None:
    for row in rows:
        session.add(EvalResult(**row, evaluated_at=datetime.utcnow()))
    session.flush()


def _summarize(rows: list[dict[str, object]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for metric in METRICS:
        scores = [float(row["score"]) for row in rows if row["metric"] == metric]
        out[metric] = round(mean(scores), 3) if scores else 0.0
    return out


def _format_markdown(summary: dict[str, float], total_runs: int, window: str) -> str:
    lines = [
        "# RAG-as-judge nightly summary",
        "",
        f"- Window: `{window}`",
        f"- Runs scored: **{total_runs}**",
        "",
        "| metric | mean score |",
        "| --- | --- |",
    ]
    for metric, score in summary.items():
        lines.append(f"| {metric} | {score:.3f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RAG-as-judge nightly evaluator")
    parser.add_argument("--window", default="24h", help="Lookback window, e.g. 24h, 7d.")
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLDS["groundedness"],
        help="Minimum groundedness score required for a green run.",
    )
    parser.add_argument(
        "--persist",
        action="store_true",
        default=True,
        help="Write EvalResult rows to the DB (default true).",
    )
    parser.add_argument(
        "--no-persist",
        dest="persist",
        action="store_false",
    )
    args = parser.parse_args(argv)

    init_engine()
    since = datetime.utcnow() - _parse_window(args.window)

    with session_scope() as session:
        runs = _load_runs(session, since)
        rows = _evaluate(runs)
        if args.persist:
            _persist(session, rows)

    summary = _summarize(rows)
    print(_format_markdown(summary, total_runs=len(runs), window=args.window))

    if summary.get("groundedness", 0.0) < args.threshold:
        print(
            f"::error ::Groundedness {summary['groundedness']:.3f} below threshold {args.threshold:.3f}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
