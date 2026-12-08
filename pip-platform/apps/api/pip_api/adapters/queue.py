"""Job queue. In-process asyncio now, Celery when you outgrow one node.

The contract is deliberately thin -- `enqueue(document_id)` -- because the unit
of work is always "extract one document". Everything inside that (per-page
parallelism, agent fan-out, retries) is the orchestrator's business, not the
broker's. That keeps the Celery migration to a single file.

A semaphore bounds concurrent documents so a 400-page upload cannot starve the
API event loop; per-page CPU work is pushed to a thread pool by the agents.
"""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from uuid import UUID

from ..config import get_settings

log = logging.getLogger("pip.queue")
settings = get_settings()


class JobQueue(ABC):
    @abstractmethod
    async def enqueue(self, document_id: UUID) -> None: ...

    @abstractmethod
    def depth(self) -> int: ...


class InProcessQueue(JobQueue):
    def __init__(self, concurrency: int):
        self._sem = asyncio.Semaphore(concurrency)
        self._tasks: set[asyncio.Task] = set()
        self._pending = 0

    async def enqueue(self, document_id: UUID) -> None:
        self._pending += 1
        task = asyncio.create_task(self._run(document_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, document_id: UUID) -> None:
        # Imported here: the pipeline imports the queue, so a module-level
        # import would be circular.
        from ..services.pipeline import run_extraction

        async with self._sem:
            self._pending -= 1
            try:
                await run_extraction(document_id)
            except Exception:
                log.exception("extraction crashed for %s", document_id)

    def depth(self) -> int:
        return self._pending

    async def drain(self) -> None:
        """Await all in-flight extractions. Used by tests and clean shutdown."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)


class CeleryQueue(JobQueue):  # pragma: no cover - requires a broker
    """Distributed mode. Requires EVENT_BACKEND=redis so the worker's progress
    events reach the API process holding the WebSocket."""

    def __init__(self, broker_url: str):
        from celery import Celery

        self.app = Celery("pip", broker=broker_url, backend=broker_url)
        self.app.conf.update(
            task_serializer="json",
            task_acks_late=True,           # redeliver if a worker dies mid-document
            worker_prefetch_multiplier=1,  # long tasks: do not hoard
            task_track_started=True,
        )

    async def enqueue(self, document_id: UUID) -> None:
        self.app.send_task("pip.extract_document", args=[str(document_id)])

    def depth(self) -> int:
        insp = self.app.control.inspect()
        reserved = insp.reserved() or {}
        return sum(len(v) for v in reserved.values())


_queue: JobQueue | None = None


def queue() -> JobQueue:
    global _queue
    if _queue is None:
        if settings.queue_backend == "celery":
            if settings.event_backend != "redis":
                raise RuntimeError(
                    "QUEUE_BACKEND=celery requires EVENT_BACKEND=redis: the worker "
                    "publishes progress from a different process than the WebSocket."
                )
            _queue = CeleryQueue(settings.broker_url)
        else:
            _queue = InProcessQueue(settings.max_concurrent_documents)
    return _queue
