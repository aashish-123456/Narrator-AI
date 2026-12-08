"""Celery worker entrypoint (QUEUE_BACKEND=celery).

    celery -A pip_api.adapters.celery_worker.app worker --concurrency=2

The task body is one line, because the orchestrator already owns everything that
makes a document extraction resumable and crash-safe. Celery's job here is only
to move `document_id` to a machine with a free core -- not to know anything
about extraction.

Two things this module has to get right:

  * The pipeline is async and Celery tasks are sync, so each task drives its own
    event loop. `asyncio.run` per task is correct here: tasks are long (seconds
    to minutes), so loop setup is free, and a shared loop across a prefork pool
    would be shared across processes that cannot see it.
  * EVENT_BACKEND must be redis. A worker publishing progress into an in-memory
    bus would emit events into its own process and the browser would see a hang.
    The queue factory refuses to build a CeleryQueue otherwise; this asserts the
    same invariant from the worker side, where the mistake actually shows up.
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from celery import Celery

from ..config import get_settings

log = logging.getLogger("pip.worker")
settings = get_settings()

if settings.event_backend != "redis":
    raise RuntimeError(
        "Celery workers require EVENT_BACKEND=redis. With an in-memory bus the "
        "worker's progress events never reach the API process holding the "
        "WebSocket, and the UI silently shows no progress at all."
    )

app = Celery("pip", broker=settings.broker_url, backend=settings.broker_url)
app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_acks_late=True,           # a worker dying mid-document redelivers it
    worker_prefetch_multiplier=1,  # long tasks: do not let one worker hoard
    task_track_started=True,
    task_time_limit=60 * 60,       # a 500-page scan is slow, but not infinite
)


@app.task(name="pip.extract_document", bind=True, max_retries=2)
def extract_document(self, document_id: str) -> dict:
    from ..services.pipeline import run_extraction

    log.info("worker picked up document %s", document_id)
    try:
        asyncio.run(run_extraction(UUID(document_id)))
    except Exception as exc:
        # run_extraction already marks the document FAILED and tells the UI, so a
        # retry here is for infrastructure faults (broker blip, DB failover),
        # not for bad PDFs -- those are already a terminal, visible state.
        log.exception("worker error on %s; retrying", document_id)
        raise self.retry(exc=exc, countdown=30)
    return {"document_id": document_id, "status": "done"}
