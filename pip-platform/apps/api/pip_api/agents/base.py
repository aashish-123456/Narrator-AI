"""Agent contract + shared execution context.

Every agent is a node in the orchestrator's graph. It receives a Context (the
document, its pages, storage, the LLM gateway, the event bus) and mutates
regions in place. Two invariants hold for all agents:

  * They emit a region event on every state transition, so the UI highlight is
    a projection of real database state rather than a simulation.
  * They never raise into the orchestrator. A failed agent marks its regions
    FAILED and records the error in agent_runs; the document still finishes and
    the failure surfaces in the coverage report and the review queue.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from ..adapters.events import bus, page_event, region_event
from ..adapters.llm import LLMGateway
from ..config import get_settings
from ..db.models import AgentRun, Document, Page, Region, RegionStatus

if TYPE_CHECKING:
    import fitz

log = logging.getLogger("pip.agents")
settings = get_settings()


@dataclass
class Context:
    db: Session
    document: Document
    pdf: "fitz.Document"
    llm: LLMGateway
    stage: str = "init"
    # Rasterised page PNGs, lazily cached: many agents need the same pixels and
    # re-rendering a 150dpi page per agent is the single biggest avoidable cost.
    _rasters: dict[int, bytes] = field(default_factory=dict)

    def raster(self, page_number: int) -> bytes:
        if page_number not in self._rasters:
            pg = self.pdf[page_number - 1]
            pix = pg.get_pixmap(dpi=settings.raster_dpi)
            self._rasters[page_number] = pix.tobytes("png")
        return self._rasters[page_number]

    def crop(self, page_number: int, bbox: list[float], pad: float = 0.01) -> bytes:
        """Render a normalised bbox to PNG, with a little padding.

        Padding matters: layout boxes clip glyph ascenders and diagram arrow-
        heads, and a VLM asked to read a clipped flowchart will invent the
        missing edges.
        """
        import fitz

        pg = self.pdf[page_number - 1]
        w, h = pg.rect.width, pg.rect.height
        x0, y0, x1, y1 = bbox
        rect = fitz.Rect(
            max(0.0, (x0 - pad)) * w,
            max(0.0, (y0 - pad)) * h,
            min(1.0, (x1 + pad)) * w,
            min(1.0, (y1 + pad)) * h,
        )
        # Diagram/table crops get extra resolution: the VLM is reading fine
        # rules and small labels, and 150dpi loses them.
        pix = pg.get_pixmap(clip=rect, dpi=max(settings.raster_dpi, 200))
        return pix.tobytes("png")

    async def emit_region(self, region: Region, page_number: int) -> None:
        await bus().publish(str(self.document.id), region_event(region, page_number, self.stage))

    async def emit_page(self, page: Page) -> None:
        await bus().publish(str(self.document.id), page_event(page, self.stage))

    async def mark(self, region: Region, page_number: int, status: RegionStatus, **kw) -> None:
        """Transition a region and broadcast it. The UI colour is `status`.

        `confidence` is clamped to [0, 100] (and NaN/inf coerced to 0) before it is stored: the DB
        enforces ``0 <= confidence <= 100`` (ck_region_conf), and a model-supplied confidence can
        occasionally fall outside that range. Without the clamp a single bad value raises an
        IntegrityError on flush, which poisons the shared session and aborts the whole extraction.
        Valid values are unchanged, so routing/output are identical; this only prevents the crash."""
        region.status = status
        for k, v in kw.items():
            if k == "confidence" and v is not None:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    v = 0.0
                if v != v or v in (float("inf"), float("-inf")):  # NaN or infinity
                    v = 0.0
                v = max(0.0, min(100.0, v))
            setattr(region, k, v)
        self.db.flush()
        await self.emit_region(region, page_number)


def vision_concurrency() -> int:
    """How many per-region vision model calls to run at once. The model calls are independent
    I/O-bound HTTP requests, so running several concurrently turns a serial wait of N calls into
    ~ceil(N / concurrency). Bounded (and tunable via PIP_VISION_CONCURRENCY) because the hosted
    model pool rate-limits; the gateway degrades gracefully on a throttled call, so an occasional
    429 costs one region's coverage, never the run. Set PIP_VISION_CONCURRENCY=1 to restore the
    old serial behaviour."""
    try:
        return max(1, min(16, int(os.environ.get("PIP_VISION_CONCURRENCY", "6"))))
    except (TypeError, ValueError):
        return 6


async def gather_regions(coros) -> None:
    """Run independent per-region agent coroutines concurrently, bounded by vision_concurrency().

    Each coroutine must fully handle ONE region (mark + model call + store). This is safe on the
    single extraction event loop: every shared-session operation (db.add / db.flush) is synchronous
    and completes atomically between `await` points, so interleaved coroutines never corrupt the
    SQLAlchemy session. One failed region never aborts the batch."""
    coros = list(coros)
    if not coros:
        return
    if len(coros) == 1:
        await coros[0]
        return
    sem = asyncio.Semaphore(vision_concurrency())

    async def _guard(c):
        async with sem:
            return await c

    await asyncio.gather(*[_guard(c) for c in coros], return_exceptions=True)


class Agent(ABC):
    """Base agent. `name` appears in region.extracting_agent and agent_runs."""

    name: str = "agent"
    #: Human-readable pipeline stage, surfaced on the frontend timeline.
    stage: str = "extract"

    @abstractmethod
    async def run(self, ctx: Context) -> None: ...

    async def __call__(self, ctx: Context) -> None:
        ctx.stage = self.stage
        t0 = time.perf_counter()
        status, err = "ok", None
        try:
            await self.run(ctx)
        except Exception as e:  # never propagate: one bad agent != a dead document
            status, err = "failed", f"{type(e).__name__}: {e}"
            log.exception("agent %s failed on document %s", self.name, ctx.document.id)
        finally:
            ctx.db.add(
                AgentRun(
                    document_id=ctx.document.id,
                    agent=self.name,
                    status=status,
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    llm_provider=ctx.llm.provider.name if ctx.llm.provider.name != "none" else None,
                    cost_usd=0.0,  # per-call cost is attributed by record_llm() below
                    error=err,
                )
            )
            ctx.db.commit()

    @staticmethod
    def record_llm(ctx: Context, resp, page_number: int | None, agent_name: str) -> None:
        """Attribute one LLM call's tokens/cost to this agent for the cost dashboard."""
        if resp.provider == "none":
            return
        ctx.db.add(
            AgentRun(
                document_id=ctx.document.id,
                page_number=page_number,
                agent=f"{agent_name}:llm",
                status="ok" if resp.data is not None else "failed",
                duration_ms=0,
                llm_provider=resp.provider,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cost_usd=resp.cost_usd,
                error=None if resp.data is not None else "unparseable or empty response",
            )
        )
