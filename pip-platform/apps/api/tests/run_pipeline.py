"""End-to-end harness: push a PDF through the real pipeline and report.

Runs the actual agents against the actual database -- no mocks. This is the
script that tells us whether the coverage claim is true.
"""
from __future__ import annotations

import asyncio
import hashlib
import sys
import uuid
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pip_api.adapters.storage import doc_key, storage  # noqa: E402
from pip_api.db.base import init_db, session_scope  # noqa: E402
from pip_api.db.models import (  # noqa: E402
    AgentRun, Document, DocStatus, IndexEntry, Organization, Page, Region, RegionStatus, User,
)
from pip_api.services.bootstrap import bootstrap_org  # noqa: E402
from pip_api.services.pipeline import run_extraction  # noqa: E402


async def main(pdf_path: str) -> int:
    init_db()
    bootstrap_org()

    raw = Path(pdf_path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()

    with session_scope() as db:
        org = db.query(Organization).filter(Organization.slug == "default").one()
        user = db.query(User).filter(User.org_id == org.id).first()

        old = db.query(Document).filter(Document.file_hash == digest).one_or_none()
        if old:
            db.delete(old)
            db.flush()

        doc_id = uuid.uuid4()
        key = doc_key(org.id, doc_id, "source", "original.pdf")
        storage().put(key, raw)
        db.add(Document(
            id=doc_id, org_id=org.id, filename=Path(pdf_path).name, file_hash=digest,
            file_size=len(raw), storage_key=key, status=DocStatus.QUEUED, uploaded_by=user.id,
        ))

    print(f"\n▶ extracting {Path(pdf_path).name} ...\n")
    await run_extraction(doc_id)

    with session_scope() as db:
        doc = db.query(Document).filter(Document.id == doc_id).one()
        pages = db.query(Page).filter(Page.document_id == doc_id).order_by(Page.page_number).all()

        print("═" * 78)
        print(f"  {doc.filename}")
        print(f"  status={doc.status.value}  type={doc.document_type}  quality={doc.source_quality}")
        print(f"  COVERAGE {doc.coverage_pct:.2f}%   CONFIDENCE {doc.confidence:.1f}%")
        print("═" * 78)

        fields = (doc.doc_metadata or {}).get("fields", {})
        print("\n  METADATA")
        for k, v in fields.items():
            if v:
                print(f"    {k:<18} {v}")

        idx = db.query(IndexEntry).filter(IndexEntry.document_id == doc_id).order_by(
            IndexEntry.ordinal).all()
        src = (doc.doc_metadata or {}).get("index", {}).get("source")
        print(f"\n  INDEX  ({len(idx)} entries, source={src})")
        for e in idx[:6]:
            print(f"    {'  ' * (e.level - 1)}{e.title}  → p.{e.target_page}")

        print(f"\n  {'PAGE':<5}{'KIND':<9}{'COV':>7}{'CONF':>7}{'RGN':>5}   CATEGORIES")
        print("  " + "─" * 74)
        cat_total = Counter()
        status_total = Counter()
        for p in pages:
            regs = db.query(Region).filter(Region.page_id == p.id).all()
            cats = Counter(r.category.value for r in regs)
            for r in regs:
                cat_total[r.category.value] += 1
                status_total[r.status.value] += 1
            flag = " " if p.coverage_pct >= 99.99 else "!"
            desc = " ".join(f"{k}:{v}" for k, v in sorted(cats.items()))
            print(f" {flag}{p.page_number:<5}{p.kind.value:<9}{p.coverage_pct:>6.1f}%"
                  f"{p.confidence:>6.1f}%{len(regs):>5}   {desc}")

        print("\n  REGIONS BY CATEGORY   ", dict(cat_total))
        print("  REGIONS BY STATUS     ", dict(status_total))

        # Did the hard cases actually work?
        print("\n  HARD-CASE CHECKS")
        tables = db.query(Region).join(Page).filter(
            Page.document_id == doc_id, Region.kind == "table").all()
        with_grid = [r for r in tables if r.table and r.table.n_rows > 0]
        conts = [r for r in tables if r.table and r.table.continues_from_id]
        print(f"    tables detected            {len(tables)}  (with recovered grid: {len(with_grid)})")
        print(f"    multi-page continuations   {len(conts)}")

        diagrams = db.query(Region).join(Page).filter(
            Page.document_id == doc_id, Region.category == "diagram").all()
        graphed = [r for r in diagrams if r.visual and r.visual.graph.get("nodes")]
        print(f"    vector diagrams found      {len(diagrams)}  (decomposed to graph: {len(graphed)})")

        scanned = [p for p in pages if p.kind.value == "scanned"]
        scan_regions = sum(
            len(db.query(Region).filter(Region.page_id == p.id).all()) for p in scanned)
        print(f"    scanned pages              {len(scanned)}  (regions extracted: {scan_regions})")

        orphans = db.query(Region).join(Page).filter(
            Page.document_id == doc_id, Region.extracting_agent == "OrphanRecovery").count()
        print(f"    orphans recovered by sweep {orphans}")

        caps = db.query(Region).join(Page).filter(
            Page.document_id == doc_id, Region.category == "caption").all()
        linked = [c for c in caps if c.caption and c.caption.target_region_id]
        print(f"    captions                   {len(caps)}  (linked to a target: {len(linked)})")

        qa = (doc.doc_metadata or {}).get("qa", {})
        llm = (doc.doc_metadata or {}).get("llm", {})
        print(f"\n  QA issues {qa.get('issue_count', 0)}   review queue {qa.get('review_queue_size', 0)}")
        print(f"  LLM {llm.get('provider')} calls={llm.get('calls', 0)} "
              f"cost=${llm.get('cost_usd', 0):.4f}")

        runs = db.query(AgentRun).filter(AgentRun.document_id == doc_id).all()
        by_agent: dict[str, int] = {}
        for r in runs:
            by_agent[r.agent] = by_agent.get(r.agent, 0) + r.duration_ms
        print("\n  AGENT TIMING (ms)")
        for a, ms in sorted(by_agent.items(), key=lambda x: -x[1])[:12]:
            print(f"    {a:<26}{ms:>7}")
        failed = [r for r in runs if r.status == "failed"]
        if failed:
            print("\n  ⚠ AGENT FAILURES")
            for r in failed:
                print(f"    {r.agent}: {r.error}")

        if doc.error:
            print(f"\n  ⚠ DOCUMENT ERROR: {doc.error}")
            return 1
        return 0


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "var/sample_protocol.pdf"
    raise SystemExit(asyncio.run(main(path)))
