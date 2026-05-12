"""Job queue abstraction backed by Redis with an in-memory fallback for tests."""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass
class Job:
    """A job message exchanged between API producers and workers."""

    job_id: str
    run_id: str
    organization_id: str
    workflow_type: str
    attempt: int = 1
    max_attempts: int = 3
    enqueued_at: float = 0.0
    payload: dict[str, Any] | None = None

    @classmethod
    def from_json(cls, raw: str) -> Job:
        data = json.loads(raw)
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.__dict__, default=str)


class JobQueue(Protocol):
    def enqueue(self, job: Job) -> None: ...
    def dequeue(self, timeout: float = 5.0) -> Job | None: ...
    def dead_letter(self, job: Job, error: str) -> None: ...
    def size(self) -> int: ...


class InMemoryJobQueue:
    """Fallback queue used in tests and when Redis is unavailable."""

    def __init__(self) -> None:
        self._items: deque[Job] = deque()
        self._dead: list[tuple[Job, str]] = []

    def enqueue(self, job: Job) -> None:
        job.enqueued_at = job.enqueued_at or time.time()
        self._items.append(job)

    def dequeue(self, timeout: float = 5.0) -> Job | None:
        if not self._items:
            return None
        return self._items.popleft()

    def dead_letter(self, job: Job, error: str) -> None:
        self._dead.append((job, error))

    def size(self) -> int:
        return len(self._items)

    @property
    def dead_letters(self) -> list[tuple[Job, str]]:
        return list(self._dead)


class RedisJobQueue:
    """Redis-backed FIFO queue using BLPOP for blocking reads."""

    def __init__(self, redis_client, queue_name: str = "workflows") -> None:
        self.client = redis_client
        self.queue_name = queue_name
        self.dead_letter_queue = f"{queue_name}:dead"

    def enqueue(self, job: Job) -> None:
        job.enqueued_at = job.enqueued_at or time.time()
        self.client.rpush(self.queue_name, job.to_json())

    def dequeue(self, timeout: float = 5.0) -> Job | None:
        result = self.client.blpop([self.queue_name], timeout=int(timeout))
        if not result:
            return None
        _, raw = result
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return Job.from_json(raw)

    def dead_letter(self, job: Job, error: str) -> None:
        payload = {"job": job.__dict__, "error": error, "at": time.time()}
        self.client.rpush(self.dead_letter_queue, json.dumps(payload, default=str))

    def size(self) -> int:
        return int(self.client.llen(self.queue_name))


def build_queue(redis_url: str | None, queue_name: str = "workflows") -> JobQueue:
    """Construct a queue backed by Redis if possible, falling back to in-memory."""

    if not redis_url:
        return InMemoryJobQueue()
    try:
        import redis  # type: ignore

        client = redis.Redis.from_url(redis_url, socket_connect_timeout=2)
        client.ping()
        return RedisJobQueue(client, queue_name=queue_name)
    except Exception as exc:  # pragma: no cover - environmental
        logger.warning("Falling back to in-memory queue: %s", exc)
        return InMemoryJobQueue()


__all__ = ["InMemoryJobQueue", "Job", "JobQueue", "RedisJobQueue", "build_queue"]
