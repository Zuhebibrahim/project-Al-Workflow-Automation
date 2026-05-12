"""Legacy in-memory store kept for backwards compatibility and tests.

New code should use ``apps.api.app.repository.SqlWorkflowRepository`` via the
FastAPI dependencies defined in :mod:`apps.api.app.dependencies`.
"""

from __future__ import annotations

from collections import OrderedDict

from apps.api.app.schemas import WorkflowRun, WorkflowStatus


class InMemoryWorkflowStore:
    """Replaceable store that mirrors the persistence contract for the demo."""

    def __init__(self) -> None:
        self._runs: OrderedDict[str, WorkflowRun] = OrderedDict()

    def save(self, run: WorkflowRun) -> WorkflowRun:
        self._runs[run.id] = run
        return run

    def get(self, run_id: str) -> WorkflowRun | None:
        return self._runs.get(run_id)

    def list(self) -> list[WorkflowRun]:
        return list(reversed(self._runs.values()))

    def by_status(self, status: WorkflowStatus) -> list[WorkflowRun]:
        return [run for run in self.list() if run.status == status]

    def clear(self) -> None:
        self._runs.clear()


workflow_store = InMemoryWorkflowStore()
