"""Phase 5 — Document assembly verification (template hash, export metrics)."""
from __future__ import annotations

import json

from _phase_common import (
    OUT, TEMPLATE, EXPECTED_TEMPLATE_SHA, BUILD_REPORT, pick_csr, docx_metrics, file_sha256,
)


def run() -> None:
    csr = pick_csr()
    metrics = docx_metrics(csr)
    tpl_hash = file_sha256(TEMPLATE)
    placed = []
    if BUILD_REPORT.is_file():
        placed = json.loads(BUILD_REPORT.read_text(encoding="utf-8")).get("placed_key", [])

    lines = [
        f"template_path={TEMPLATE}",
        f"template_sha256={tpl_hash}",
        f"expected_sha256={EXPECTED_TEMPLATE_SHA}",
        f"template_hash_match={'PASS' if tpl_hash == EXPECTED_TEMPLATE_SHA else 'FAIL'}",
        f"csr_docx={csr}",
        f"w_tbl={metrics['w_tbl']}",
        f"table_s_captions={metrics['table_s']}",
        f"figure_s_captions={metrics['figure_s']}",
        f"placed_key_count={len(placed)}",
    ]
    (OUT / "PROTECTED_HASH_VERIFICATION.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    status = "PASS" if tpl_hash == EXPECTED_TEMPLATE_SHA else "FAIL"
    if metrics["w_tbl"] < 12:
        status = "PARTIAL"
    (OUT / "PHASE_5_ASSEMBLY.md").write_text(
        f"# Phase 5 — Assembly\n\n**Status:** {status}\n\n" + "\n".join(f"- {ln}" for ln in lines),
        encoding="utf-8",
    )
    print(f"Phase 5 assembly verification: {status}")


if __name__ == "__main__":
    run()