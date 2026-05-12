"""Run the golden dataset against the workflow runtime and report results."""

from __future__ import annotations

import argparse
import json
from typing import Any

from packages.agents.workflows import run_workflow
from packages.evals.datasets import GOLDEN_CASES, GoldenCase


def _evaluate_case(case: GoldenCase) -> dict[str, Any]:
    state = run_workflow(case.request)
    result = state.result
    if result is None:
        return {
            "name": case.name,
            "passed": False,
            "reason": "missing_result",
            "tags": case.tags,
        }

    output_blob = (
        f"{result.recommendation} {result.summary} {result.structured_output}".lower()
    )
    missing = [token for token in case.expected_contains if token.lower() not in output_blob]
    keys_missing = [key for key in case.expected_keys if key not in result.structured_output]

    review_matches = result.requires_human_review == case.requires_human_review
    citation_ok = len(result.citations) >= case.min_citations
    passed = not missing and not keys_missing and review_matches and citation_ok

    return {
        "name": case.name,
        "passed": passed,
        "missing_tokens": missing,
        "missing_keys": keys_missing,
        "review_matches": review_matches,
        "citation_count": len(result.citations),
        "confidence": round(result.confidence, 3),
        "tags": case.tags,
    }


def evaluate(cases: list[GoldenCase] | None = None) -> dict[str, Any]:
    cases = cases or GOLDEN_CASES
    results = [_evaluate_case(case) for case in cases]
    passed_count = sum(1 for item in results if item["passed"])
    score = round((passed_count / max(len(results), 1)) * 100, 1)
    by_tag: dict[str, dict[str, int]] = {}
    for item in results:
        for tag in item.get("tags", []):
            bucket = by_tag.setdefault(tag, {"passed": 0, "total": 0})
            bucket["total"] += 1
            if item["passed"]:
                bucket["passed"] += 1
    return {
        "passed": passed_count,
        "total": len(results),
        "score": score,
        "by_tag": by_tag,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run workflow eval suite")
    parser.add_argument("--threshold", type=float, default=80.0, help="Minimum passing score")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    report = evaluate()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Eval score: {report['score']}% ({report['passed']}/{report['total']})")
        for item in report["results"]:
            status = "PASS" if item["passed"] else "FAIL"
            print(f"  {status} {item['name']} (citations={item.get('citation_count', 0)})")
        for tag, totals in report.get("by_tag", {}).items():
            print(f"  tag={tag}: {totals['passed']}/{totals['total']}")

    if report["score"] < args.threshold:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
