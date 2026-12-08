"""Event bus that drives the live region highlighting.

Agents publish one event per region state transition; the WebSocket gateway
subscribes per-document and fans out to connected browsers. In-memory works for
a single API process. With Celery workers the publisher lives in a *different*
process from the WebSocket, so the Redis backend is mandatory there -- that is
the only reason this abstraction exists.
"""
from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Any, AsyncIterator

from ..config import get_settings

log = logging.getLogger("pip.events")
settings = get_settings()


class EventBus(ABC):
    @abstractmethod
    async def publish(self, document_id: str, event: dict[str, Any]) -> None: ...

    @abstractmethod
    async def subscribe(self, document_id: str) -> AsyncIterator[dict[str, Any]]: ...


class MemoryEventBus(EventBus):
    def __init__(self) -> None:
        self._subs: dict[str, list[asyncio.Queue]] = defaultdict(list)

    async def publish(self, document_id: str, event: dict[str, Any]) -> None:
        for q in list(self._subs.get(document_id, [])):
            # Drop rather than block: a stalled browser must never stall an agent.
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("subscriber lagging on %s; dropping event", document_id)

    async def subscribe(self, document_id: str) -> AsyncIterator[dict[str, Any]]:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subs[document_id].append(q)
        try:
            while True:
                yield await q.get()
        finally:
            self._subs[document_id].remove(q)
            if not self._subs[document_id]:
                del self._subs[document_id]


class RedisEventBus(EventBus):  # pragma: no cover - requires a redis server
    def __init__(self, url: str):
        import redis.asyncio as aioredis

        self._redis = aioredis.from_url(url, decode_responses=True)

    @staticmethod
    def _chan(document_id: str) -> str:
        return f"pip:doc:{document_id}:events"

    async def publish(self, document_id: str, event: dict[str, Any]) -> None:
        await self._redis.publish(self._chan(document_id), json.dumps(event))

    async def subscribe(self, document_id: str) -> AsyncIterator[dict[str, Any]]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(self._chan(document_id))
        try:
            async for msg in pubsub.listen():
                if msg.get("type") == "message":
                    yield json.loads(msg["data"])
        finally:
            await pubsub.unsubscribe(self._chan(document_id))
            await pubsub.close()


_bus: EventBus | None = None


def bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = RedisEventBus(settings.redis_url) if settings.event_backend == "redis" else MemoryEventBus()
    return _bus


# ---- event constructors (the wire contract with the frontend) -------------
def region_event(region, page_number: int, stage: str) -> dict:
    return {
        "type": "region.updated",
        "region_id": str(region.id),
        "page": page_number,
        "category": region.category.value,
        "kind": region.kind.value,
        "status": region.status.value,
        "bbox": region.bbox,
        "confidence": round(region.confidence, 1),
        "agent": region.extracting_agent,
        "escalated": region.escalated,
        "stage": stage,
    }


def progress_event(document_id: str, *, stage: str, coverage: float, pages_done: int,
                   pages_total: int, message: str = "") -> dict:
    return {
        "type": "document.progress",
        "document_id": document_id,
        "stage": stage,
        "coverage": round(coverage, 1),
        "pages_done": pages_done,
        "pages_total": pages_total,
        "message": message,
    }


def page_event(page, stage: str) -> dict:
    return {
        "type": "page.updated",
        "page": page.page_number,
        "kind": page.kind.value,
        "status": page.status.value,
        "coverage": round(page.coverage_pct, 1),
        "coverage_detail": page.coverage_detail,
        "confidence": round(page.confidence, 1),
        "stage": stage,
    }


def terminal_event(document_id: str, status: str, coverage: float, error: str | None = None) -> dict:
    return {
        "type": "document.complete",
        "document_id": document_id,
        "status": status,
        "coverage": round(coverage, 1),
        "error": error,
    }
