"""Command-line entrypoint for the prompt-injection eval suite."""

from __future__ import annotations

import sys

from packages.evals.prompt_injection import run_prompt_injection_evals


def main() -> int:
    summary = run_prompt_injection_evals()
    print(f"prompt-injection evals: {summary['passed']}/{summary['total']} passed")
    if summary["failed"]:
        for name, reasons in summary["failed"]:
            print(f"  - {name}: {reasons}")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
