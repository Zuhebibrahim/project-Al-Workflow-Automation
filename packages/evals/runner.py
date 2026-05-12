from packages.agents.workflows import run_workflow
from packages.evals.datasets import GOLDEN_CASES


def evaluate() -> dict[str, object]:
    results = []

    for case in GOLDEN_CASES:
        state = run_workflow(case["request"])
        result = state.result
        if result is None:
            results.append({"name": case["name"], "passed": False, "reason": "missing result"})
            continue

        output_blob = f"{result.recommendation} {result.summary} {result.structured_output}".lower()
        contains_expected = all(
            expected.lower() in output_blob for expected in case["expected_contains"]
        )
        review_matches = result.requires_human_review == case["requires_human_review"]
        citation_present = len(result.citations) > 0
        passed = contains_expected and review_matches and citation_present

        results.append(
            {
                "name": case["name"],
                "passed": passed,
                "contains_expected": contains_expected,
                "review_matches": review_matches,
                "citation_present": citation_present,
                "confidence": result.confidence,
            }
        )

    passed_count = sum(1 for result in results if result["passed"])
    return {
        "passed": passed_count,
        "total": len(results),
        "score": round((passed_count / len(results)) * 100, 1),
        "results": results,
    }


def main() -> None:
    report = evaluate()
    print(f"Eval score: {report['score']}% ({report['passed']}/{report['total']})")
    for result in report["results"]:
        status = "PASS" if result["passed"] else "FAIL"
        print(f"{status} {result['name']}")


if __name__ == "__main__":
    main()
