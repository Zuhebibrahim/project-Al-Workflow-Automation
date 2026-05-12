"""Application-wide queue accessor."""

from __future__ import annotations

from apps.api.app.config import get_settings
from apps.api.app.queue import JobQueue, build_queue

_queue: JobQueue | None = None


def get_queue() -> JobQueue:
    global _queue
    if _queue is None:
        settings = get_settings()
        _queue = build_queue(settings.redis_url, settings.queue_name)
    return _queue


def set_queue(queue: JobQueue) -> None:
    """Override the queue (used for tests)."""

    global _queue
    _queue = queue


def reset_queue() -> None:
    global _queue
    _queue = None


__all__ = ["get_queue", "reset_queue", "set_queue"]
