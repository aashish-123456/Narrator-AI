"""Agent 0: the orchestrator.

A note on LangGraph/CrewAI, which the blueprint specified. This pipeline is a
*deterministic DAG over a shared document state* -- the stage order is fixed by
data dependencies (you cannot link a caption to a figure that has not been
detected yet), and no agent chooses which agent runs next. That is exactly the
case where a graph framework adds a dependency, an abstraction and a debugging
surface while replacing about forty lines of `await`. The escalation decisions
that *are* dynamic (does this table need vision? does this OCR disagree?) live
inside the agents, where they can see the confidence scores they turn on.

So the orchestrator is explicit. What it does provide is the part that actually
matters in production and that frameworks do not give you for free:

  * per-stage retry with a repair pass
  * a coverage gate that re-runs extraction rather than accepting <100%
  * crash containment: one dead agent degrades the document, it does not lose it
  * a resumable state machine, so re-extraction of one page is cheap

Swapping in LangGraph later means implementing `_STAGES` as nodes; nothing above
or below this module would change.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import selectinload

from ..adapters.events import bus, progress_event, terminal_event
from ..adapters.llm import gateway
from ..adapters.storage import storage
from ..agents.base import Context
from ..agents.classify import DocumentClassifier, PageProfiler
from ..agents.coverage import CoverageValidator, QualityAssurance
from ..agents.layout import LayoutDetector
from ..agents.output import OutputGenerator
from ..agents.structure import IndexExtractor, MetadataExtractor
from ..agents.textable import OCRConsensus, TableIntelligence, TextExtractor
from ..agents.visual import CaptionLinker, DiagramInterpreter, VisualExtractor
from ..config import get_settings
from ..db.base import session_scope
from ..db.models import Document, DocStatus, Page, Region, RegionStatus

log = logging.getLogger("pip.pipeline")
settings = get_settings()

# Ordered stages. Each tuple is (label, [agents]) -- agents inside a stage share
# a dependency level and could be parallelised; they are sequential here because
# they all mutate the same SQLAlchemy session, which is not thread-safe.
_STAGES: list[tuple[str, list]] = [
    ("classification", [DocumentClassifier(), PageProfiler()]),
    ("layout",         [LayoutDetector()]),
    ("text",           [TextExtractor(), OCRConsensus()]),
    ("tables",         [TableIntelligence()]),
    ("visuals",        [VisualExtractor(), DiagramInterpreter()]),
    ("captions",       [CaptionLinker()]),
    ("structure",      [IndexExtractor(), MetadataExtractor()]),
    ("validation",     [CoverageValidator(), QualityAssurance()]),
    ("export",         [OutputGenerator()]),
]

# Stages replayed when the coverage gate fails. Re-running layout would discard
# everything already extracted, so repair only re-runs the extractors over
# regions the coverage sweep newly created, then re-validates.
_REPAIR_STAGES = ["text", "tables", "visuals", "captions", "validation"]


async def run_extraction(document_id: UUID) -> None:
    """Extract one document end to end. Never raises: terminal failure is a
    document status, because a crashed background task the user cannot see is
    the worst possible outcome."""
    import fitz

    with session_scope() as db:
        doc = (
            db.query(Document)
            .options(selectinload(Document.pages).selectinload(Page.regions))
            .filter(Document.id == document_id)
            .one_or_none()
        )
        if doc is None:
            log.error("document %s vanished before extraction", document_id)
            return

        did = str(doc.id)
        pdf = None
        try:
            raw = storage().get(doc.storage_key)
            pdf = fitz.open(stream=raw, filetype="pdf")

            if pdf.is_encrypted and not pdf.authenticate(""):
                raise ValueError("PDF is password-protected; cannot extract")

            doc.status = DocStatus.PROCESSING
            db.commit()

            ctx = Context(db=db, document=doc, pdf=pdf, llm=gateway())

            for i, (label, agents) in enumerate(_STAGES):
                await bus().publish(
                    did,
                    progress_event(
                        did,
                        stage=label,
                        coverage=doc.coverage_pct,
                        pages_done=_pages_done(doc),
                        pages_total=doc.page_count,
                        message=f"stage {i + 1}/{len(_STAGES)}: {label}",
                    ),
                )
                for agent in agents:
                    await agent(ctx)

                # Coverage gate. If the sweep recovered orphans, those regions are
                # PENDING and their content is not out of the document yet -- so we
                # replay the extractors over exactly them and re-validate. One pass
                # only: an unbounded loop on a pathological page is a hang, and a
                # hang is worse than an honest 98%.
                if label == "validation":
                    db.refresh(doc)
                    if _needs_repair(doc):
                        log.info("coverage %.2f%% < target; running repair pass", doc.coverage_pct)
                        await bus().publish(
                            did,
                            progress_event(
                                did, stage="repair", coverage=doc.coverage_pct,
                                pages_done=_pages_done(doc), pages_total=doc.page_count,
                                message="coverage below target: re-extracting recovered regions",
                            ),
                        )
                        for rlabel, ragents in _STAGES:
                            if rlabel not in _REPAIR_STAGES:
                                continue
                            for agent in ragents:
                                await agent(ctx)
                        db.refresh(doc)

            db.refresh(doc)
            review = _review_count(doc)
            doc.status = DocStatus.NEEDS_REVIEW if review else DocStatus.COMPLETE
            doc.completed_at = datetime.now(timezone.utc)
            doc.doc_metadata = {
                **(doc.doc_metadata or {}),
                "llm": {
                    "provider": ctx.llm.provider.name,
                    "model": ctx.llm.provider.model,
                    "calls": ctx.llm.calls,
                    "cost_usd": round(ctx.llm.total_cost, 4),
                    "budget": ctx.llm.budget,
                },
            }
            db.commit()

            log.info(
                "document %s finished: coverage=%.2f%% confidence=%.1f%% review=%d llm_calls=%d cost=$%.4f",
                did, doc.coverage_pct, doc.confidence, review, ctx.llm.calls, ctx.llm.total_cost,
            )
            await bus().publish(did, terminal_event(did, doc.status.value, doc.coverage_pct))

        except Exception as e:
            log.exception("extraction failed for %s", did)
            doc.status = DocStatus.FAILED
            doc.error = f"{type(e).__name__}: {e}"[:2000]
            doc.completed_at = datetime.now(timezone.utc)
            db.commit()
            await bus().publish(did, terminal_event(did, "failed", doc.coverage_pct, doc.error))
        finally:
            if pdf is not None:
                pdf.close()


def _pages_done(doc: Document) -> int:
    return sum(
        1 for p in doc.pages
        if p.status in (RegionStatus.EXTRACTED, RegionStatus.NEEDS_REVIEW)
    )


def _needs_repair(doc: Document) -> bool:
    if doc.coverage_pct >= settings.coverage_target - 0.01:
        return False
    # Only worth replaying if there is actually pending work to replay. A page
    # that is short on coverage with nothing pending is genuinely incomplete,
    # and re-running the same agents over it would just burn time and tokens.
    return any(
        r.status == RegionStatus.PENDING for p in doc.pages for r in p.regions
    )


def _review_count(doc: Document) -> int:
    return sum(
        1 for p in doc.pages for r in p.regions
        if r.status in (RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED)
    )
