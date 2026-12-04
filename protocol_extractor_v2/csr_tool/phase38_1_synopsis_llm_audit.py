"""Build synopsis with/without LLM for the Deucrictibant protocol — audit field population."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "phase38_1"
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

# Match production §2 defaults
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_MODE", "ich")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "0")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM", "1")

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    load_dotenv(ROOT.parent / ".env", override=False)
except ImportError:
    pass

# With CSR_SYNOPSIS_VERBATIM=1, enrichment runs only when Table-2 LLM is enabled.
os.environ["CSR_SYNOPSIS_TABLE2_LLM"] = "1"

os.environ.setdefault("CSR_LLM_PROVIDER", os.environ.get("CSR_LLM_PROVIDER", "nvidia"))
os.environ.setdefault("CSR_LLM_ROUTING", "hosted")

import csr_builder  # noqa: E402
import csr_export as ce  # noqa: E402
import csr_synopsis  # noqa: E402
import pip_bridge  # noqa: E402


def _clip(s: str, n: int = 400) -> str:
    t = (s or "").strip()
    return t if len(t) <= n else t[: n - 3] + "..."


def _build_syn(*, use_llm: bool):
    proto = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    page = csr_builder.build_csr_title_page(proto, use_llm=False, use_llm_title=False)
    t0 = time.perf_counter()
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=page, sap_result=None, use_llm=use_llm)
    elapsed = time.perf_counter() - t0
    return syn, elapsed, proto


def _ich_rows(syn) -> list[dict]:
    ich = ce._ich_synopsis_value_map(syn)
    rows = []
    for label, _parts in csr_synopsis.SYNOPSIS_ROWS:
        key = ce._synopsis_label_norm(label)
        rows.append(
            {
                "ich_label": label,
                "ich_cell": ich.get(key, ""),
                "filled": bool((ich.get(key) or "").strip()),
            }
        )
    return rows


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol:", PROTO)
        return 2

    provider = os.environ.get("CSR_LLM_PROVIDER", "?")
    model = (
        os.environ.get("NVIDIA_MODEL")
        or os.environ.get("ANTHROPIC_MODEL")
        or os.environ.get("OPENROUTER_MODEL")
        or "default"
    )
    print(f"LLM provider={provider} model={model}")

    print("Extracting protocol (cached if available)...")
    syn_off, t_off, _ = _build_syn(use_llm=False)
    print(f"  use_llm=False done in {t_off:.1f}s")

    print("Building synopsis with LLM enrichment...")
    syn_on, t_on, _ = _build_syn(use_llm=True)
    print(f"  use_llm=True done in {t_on:.1f}s")

    log_off = {r["field_id"]: r for r in csr_synopsis.extraction_log(syn_off)}
    log_on = {r["field_id"]: r for r in csr_synopsis.extraction_log(syn_on)}

    changes: list[dict] = []
    for key in csr_synopsis.SYNOPSIS_FIELDS:
        o = syn_off.get(key)
        n = syn_on.get(key)
        ov, nv = (o.value or "").strip(), (n.value or "").strip()
        if ov == nv and (o.note or "") == (n.note or ""):
            continue
        changes.append(
            {
                "field_id": key,
                "label": csr_synopsis.SYNOPSIS_FIELDS[key],
                "before_status": log_off[key]["status"],
                "after_status": log_on[key]["status"],
                "before_preview": _clip(ov, 200),
                "after_preview": _clip(nv, 200),
                "after_note": (n.note or "")[:120],
                "after_source": n.source,
            }
        )

    ich_off = _ich_rows(syn_off)
    ich_on = _ich_rows(syn_on)
    ich_diff = []
    for a, b in zip(ich_off, ich_on):
        if (a["ich_cell"] or "").strip() == (b["ich_cell"] or "").strip():
            continue
        ich_diff.append(
            {
                "label": a["ich_label"],
                "without_llm": _clip(a["ich_cell"], 300),
                "with_llm": _clip(b["ich_cell"], 300),
            }
        )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "protocol": str(PROTO),
        "synopsis_amendment_label": getattr(syn_on, "synopsis_amendment_label", ""),
        "llm_provider": provider,
        "llm_model": model,
        "csr_synopsis_verbatim": os.environ.get("CSR_SYNOPSIS_VERBATIM"),
        "build_seconds": {"use_llm_false": round(t_off, 1), "use_llm_true": round(t_on, 1)},
        "fields_changed_by_llm": len(changes),
        "field_changes": changes,
        "ich_table1_cells_changed": len(ich_diff),
        "ich_table1_diff": ich_diff,
        "extraction_log_with_llm": csr_synopsis.extraction_log(syn_on),
        "ich_table1_with_llm": ich_on,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    json_path = OUT / f"SYNOPSIS_LLM_AUDIT_{stamp}.json"
    md_path = OUT / f"SYNOPSIS_LLM_AUDIT_{stamp}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# Synopsis LLM population audit (Deucrictibant protocol)",
        "",
        f"- **Protocol:** `{PROTO.name}`",
        f"- **Amendment:** {report['synopsis_amendment_label']}",
        f"- **LLM:** `{provider}` / `{model}`",
        f"- **`CSR_SYNOPSIS_VERBATIM`:** {report['csr_synopsis_verbatim']} "
        "(verbatim restores protocol text except `_TABLE2_LLM_FIELD_KEYS` when Table2 LLM is on)",
        f"- **Build time:** without LLM {t_off:.1f}s · with LLM {t_on:.1f}s",
        f"- **Fields changed by LLM:** {len(changes)}",
        f"- **ICH Table 1 cells changed:** {len(ich_diff)}",
        "",
        "## ICH Table 1 — values used in Word (`use_llm=True`)",
        "",
        "| Field | Filled | Status | Source | Preview |",
        "|---|:---:|---|---|---|",
    ]
    for row, el in zip(ich_on, report["extraction_log_with_llm"]):
        label = row["ich_label"]
        el_match = next((e for e in report["extraction_log_with_llm"] if e["label"] == label), None)
        if not el_match:
            el_match = el
        md_lines.append(
            f"| {label} | {'yes' if row['filled'] else '**no**'} | "
            f"{el_match.get('status', '—')} | {el_match.get('source', '—')} | "
            f"{_clip(row['ich_cell'], 120).replace('|', '/') or '*(empty)*'} |"
        )

    if ich_diff:
        md_lines += ["", "## ICH Table 1 — LLM vs no-LLM", ""]
        for d in ich_diff:
            md_lines += [
                f"### {d['label']}",
                "",
                "**Without LLM:**",
                "```",
                d["without_llm"] or "(empty)",
                "```",
                "",
                "**With LLM:**",
                "```",
                d["with_llm"] or "(empty)",
                "```",
                "",
            ]

    if changes:
        md_lines += ["", "## Underlying field changes (LLM enrichment)", ""]
        for c in changes:
            md_lines.append(f"- **{c['label']}** ({c['field_id']}): "
                            f"{c['before_status']} → {c['after_status']}; "
                            f"note: {c['after_note'] or '—'}")
            if c["after_preview"]:
                md_lines.append(f"  - value: {_clip(c['after_preview'], 160)}")

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    print(f"LLM changed {len(changes)} synopsis fields; ICH Table 1 cells differ: {len(ich_diff)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())