"""Phase 37.3 — incremental build planner (foundation; full graph wiring is later)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class TaskState(str, Enum):
    REUSED_FROM_CACHE = "REUSED_FROM_CACHE"
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    INVALIDATED = "INVALIDATED"
    NOT_REQUIRED = "NOT_REQUIRED"


@dataclass
class PlanTask:
    task_id: str
    stage: str
    state: TaskState
    reason: str = ""
    deps: list[str] = field(default_factory=list)


@dataclass
class IncrementalBuildPlanner:
    """Detect source changes and emit a minimum execution plan (preview only for now)."""

    sources: dict[str, Path]
    prior_hashes: dict[str, str] = field(default_factory=dict)

    def file_sha256(self, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    def changed_sources(self) -> dict[str, tuple[str, str]]:
        out: dict[str, tuple[str, str]] = {}
        for name, path in self.sources.items():
            if not path.is_file():
                continue
            cur = self.file_sha256(path)
            old = self.prior_hashes.get(name, "")
            if cur != old:
                out[name] = (old or "(none)", cur)
        return out

    def plan(self, *, template_changed: bool = False, model_version_changed: bool = False) -> list[PlanTask]:
        changed = self.changed_sources()
        tasks: list[PlanTask] = []

        def add(tid: str, stage: str, state: TaskState, reason: str, deps: list[str] | None = None):
            tasks.append(PlanTask(tid, stage, state, reason, deps or []))

        if not changed and not template_changed and not model_version_changed:
            add("content", "csr_content_build", TaskState.REUSED_FROM_CACHE, "No source or config change")
            add("word", "csr_word_export", TaskState.REUSED_FROM_CACHE, "No source or config change")
            return tasks

        proto_changed = "protocol" in changed
        sap_changed = "sap" in changed
        tlf_changed = "tlf" in changed

        if proto_changed:
            add("extract_protocol", "pdf_extraction", TaskState.SCHEDULED, "Protocol PDF hash changed")
            add("identity", "study_identity", TaskState.SCHEDULED, "Protocol changed", ["extract_protocol"])
            add("sec_protocol", "csr_protocol_sections", TaskState.SCHEDULED, "Protocol changed", ["identity"])
        else:
            add("sec_protocol", "csr_protocol_sections", TaskState.REUSED_FROM_CACHE, "Protocol unchanged")

        if sap_changed:
            add("extract_sap", "pdf_extraction", TaskState.SCHEDULED, "SAP PDF hash changed")
            add("sec_sap", "csr_sap_lifts", TaskState.SCHEDULED, "SAP changed", ["extract_sap"])
        else:
            add("sec_sap", "csr_sap_lifts", TaskState.NOT_REQUIRED, "SAP unchanged")

        if tlf_changed:
            add("extract_tlf", "pdf_extraction", TaskState.SCHEDULED, "TLF PDF hash changed")
            add("tlf_sum", "tlf_summaries", TaskState.SCHEDULED, "TLF changed", ["extract_tlf"])
            add("figures", "figure_narratives", TaskState.SCHEDULED, "TLF changed", ["extract_tlf"])
        else:
            add("tlf_sum", "tlf_summaries", TaskState.REUSED_FROM_CACHE, "TLF unchanged")

        if model_version_changed:
            add("llm_redraft", "section_drafting", TaskState.INVALIDATED, "Model/prompt version changed")

        if template_changed:
            add("word", "csr_word_export", TaskState.SCHEDULED, "Template changed — render only")
        else:
            add("word", "csr_word_export", TaskState.SCHEDULED, "Content plan requires Word assembly")

        return tasks

    def preview_md(self, tasks: list[PlanTask]) -> str:
        lines = ["| Task | Stage | State | Reason |", "|------|-------|-------|--------|"]
        for t in tasks:
            lines.append(f"| {t.task_id} | {t.stage} | {t.state.value} | {t.reason} |")
        return "\n".join(lines)