"""LAYER 2 — Real-document end-to-end integration harness (Phase-2 QA master prompt).

Runs the ACTUAL production pipeline over a study fixture (real Protocol/SAP/TLF PDFs) and compares
the extracted evidence against independently-verified QA truth (expected/*.json). It does NOT
bypass extraction and does NOT generate the expected truth itself — expected files are authored by
the QA/clinical team.

Fixture layout (see qa_fixtures/README.md):
    qa_fixtures/<study>/
        protocol.pdf  sap.pdf  tlf.pdf
        expected/
            study_identity.json   # {study_id, protocol_number, ...}  QA-verified truth
            tables.json           # {"expected": ["<table name>", ...]}
            figures.json          # {"expected": ["<figure caption>", ...]}
            (section_10/11/12.json, evidence.json — optional, consumed as present)

A study with NO expected/ files runs the pipeline but yields status PENDING for the checks that
have no truth to compare against (never a false PASS). Missing fixtures ⇒ PENDING, not FAIL.
"""

from __future__ import annotations

import json
import os

PIPELINE_STATES = ("PASS", "FAIL", "PENDING", "ERROR")


# ------------------------------------------------------------------ fixtures
def discover_fixtures(root: str = "qa_fixtures") -> list[str]:
    """Study fixture dirs under `root` that carry the three required PDFs. `unseen/<study>` dirs are
    included too (Layer 3 picks them out by path)."""
    out = []
    if not os.path.isdir(root):
        return out
    for dirpath, _dirs, files in os.walk(root):
        low = {f.lower() for f in files}
        if "protocol.pdf" in low and "sap.pdf" in low and "tlf.pdf" in low:
            out.append(dirpath)
    return sorted(out)


def _load_expected(study_dir: str, name: str):
    p = os.path.join(study_dir, "expected", name)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


# ------------------------------------------------------------------ comparisons
def _classify_field(extracted: str, expected: str) -> str:
    e = (extracted or "").strip().lower()
    x = (expected or "").strip().lower()
    if not x:
        return "NO_TRUTH"
    if not e:
        return "MISSING"
    if e == x or e in x or x in e:
        return "CORRECT"
    return "INCORRECT"


def _prec_recall(extracted: list, expected: list) -> dict:
    """Set-based precision/recall over normalised names (substring-tolerant)."""
    def norm(s):
        return " ".join(str(s or "").split()).lower()
    ex = [norm(s) for s in (extracted or [])]
    gt = [norm(s) for s in (expected or [])]

    def hit(g):
        return any(g and (g in e or e in g) for e in ex)

    def found(e):
        return any(g and (g in e or e in g) for g in gt)
    tp_recall = sum(1 for g in gt if hit(g))
    tp_prec = sum(1 for e in ex if found(e))
    precision = tp_prec / len(ex) if ex else (1.0 if not gt else 0.0)
    recall = tp_recall / len(gt) if gt else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "extracted_n": len(ex), "expected_n": len(gt)}


# ------------------------------------------------------------------ run one study
def run_study(study_dir: str, *, use_llm: bool = True) -> dict:
    """Run the production pipeline over one fixture and compare to expected truth.
    Returns a per-study report with a Layer-2 status. Never raises."""
    rep: dict = {"study_dir": study_dir, "status": "PENDING", "checks": {}, "errors": []}
    try:
        import pip_bridge
        import doc_identifier
        import csr_builder
        import csr_assembly
        import csr_validation
    except Exception as e:
        rep["status"] = "ERROR"
        rep["errors"].append(f"import: {type(e).__name__}: {e}")
        return rep

    def _bytes(name):
        with open(os.path.join(study_dir, name), "rb") as fh:
            return fh.read()

    # 1) extract each real PDF through the production pipeline (no bypass)
    try:
        proto = pip_bridge.extract_pdf(_bytes("protocol.pdf"), "protocol.pdf")
        sap = pip_bridge.extract_pdf(_bytes("sap.pdf"), "sap.pdf")
        tlf = pip_bridge.extract_pdf(_bytes("tlf.pdf"), "tlf.pdf")
    except Exception as e:
        rep["status"] = "ERROR"
        rep["errors"].append(f"extract_pdf: {type(e).__name__}: {e}")
        return rep

    # 2) document classification (#5) — content-based, compared to the folder's role naming
    cls = {}
    for role, res, fname in (("protocol", proto, "protocol.pdf"), ("sap", sap, "sap.pdf"),
                             ("tlf", tlf, "tlf.pdf")):
        try:
            c = doc_identifier.classify_document(_bytes(fname), fname, use_llm=use_llm)
            cls[role] = {"expected": role, "detected": getattr(c, "label", ""),
                         "correct": getattr(c, "label", "") == role,
                         "confidence": round(float(getattr(c, "confidence", 0)), 1)}
        except Exception as e:
            cls[role] = {"expected": role, "detected": "", "correct": False, "error": str(e)}
    rep["checks"]["document_classification"] = cls

    # 3) build the CSR page (identity, §11/§12 maps) + assemble + dedupe TLF tables
    try:
        page = csr_builder.build_csr_title_page(proto)
        items = list(csr_assembly.tlf_items(tlf))
        items, dropped = csr_assembly.dedupe_tlf_items(items)
    except Exception as e:
        rep["status"] = "ERROR"
        rep["errors"].append(f"build/assemble: {type(e).__name__}: {e}")
        return rep

    # 4) study identity vs QA truth (#4)
    exp_id = _load_expected(study_dir, "study_identity.json")
    ctx = getattr(page, "study_context", None)
    if exp_id and ctx is not None:
        fields = {}
        for key in ("study_id", "protocol_number", "study_title", "sponsor", "indication", "phase"):
            got = getattr(getattr(ctx, key, None), "normalized", "") \
                if hasattr(getattr(ctx, key, None), "normalized") else ""
            fields[key] = {"expected": exp_id.get(key, ""), "extracted": got,
                           "verdict": _classify_field(got, exp_id.get(key, ""))}
        wrong = [k for k, v in fields.items() if v["verdict"] == "INCORRECT"]
        rep["checks"]["study_identity"] = {"fields": fields,
                                           "status": "FAIL" if wrong else "PASS"}
    else:
        rep["checks"]["study_identity"] = {"status": "PENDING",
                                           "reason": "no expected/study_identity.json"}

    # 5) run the full validation orchestrator (identity, contamination, §12, reconcile, MACE, gate)
    try:
        vrep = csr_validation.validate_study(page, items, protocol_result=proto,
                                             duplicates_removed=len(dropped))
        rep["checks"]["validation_gate"] = vrep.get("quality_gate", {})
        rep["checks"]["metrics"] = vrep.get("metrics", {})
    except Exception as e:
        rep["errors"].append(f"validate_study: {type(e).__name__}: {e}")

    # 6) table / figure precision-recall vs QA truth (#29)
    exp_tables = _load_expected(study_dir, "tables.json")
    if exp_tables:
        rep["checks"]["tables"] = _prec_recall([getattr(i, "name", "") for i in items],
                                               exp_tables.get("expected", []))
    else:
        rep["checks"]["tables"] = {"status": "PENDING", "reason": "no expected/tables.json"}
    exp_figs = _load_expected(study_dir, "figures.json")
    try:
        import csr_figures
        figs = csr_figures.collect_figures(proto, [tlf], sap, ctx)
        fig_names = [f.caption for f in figs]
    except Exception:
        fig_names = []
    if exp_figs:
        rep["checks"]["figures"] = _prec_recall(fig_names, exp_figs.get("expected", []))
    else:
        rep["checks"]["figures"] = {"status": "PENDING", "reason": "no expected/figures.json"}

    # ---- roll up the study status --------------------------------------------------------------
    subs = rep["checks"]
    hard_fail = (subs.get("study_identity", {}).get("status") == "FAIL"
                 or subs.get("validation_gate", {}).get("status") == "FAIL"
                 or any(not v.get("correct", True) for v in cls.values()))
    have_truth = bool(exp_id or exp_tables or exp_figs)
    if rep["errors"]:
        rep["status"] = "ERROR"
    elif hard_fail:
        rep["status"] = "FAIL"
    elif not have_truth:
        rep["status"] = "PENDING"      # pipeline ran, but no QA truth to verify against
    else:
        rep["status"] = "PASS"
    return rep


def run_layer2(root: str = "qa_fixtures", *, use_llm: bool = True) -> dict:
    """Run every non-unseen fixture. Returns {status, studies:[per-study report]}."""
    dirs = [d for d in discover_fixtures(root) if "unseen" not in d.replace("\\", "/").split("/")]
    return _roll(dirs, use_llm)


def run_layer3(root: str = "qa_fixtures", *, use_llm: bool = True) -> dict:
    """Run the unseen-study generalization fixtures (qa_fixtures/unseen/<study>/)."""
    dirs = [d for d in discover_fixtures(root) if "unseen" in d.replace("\\", "/").split("/")]
    return _roll(dirs, use_llm)


def _roll(dirs, use_llm) -> dict:
    if not dirs:
        return {"status": "PENDING", "reason": "no fixtures present", "studies": []}
    studies = [run_study(d, use_llm=use_llm) for d in dirs]
    if any(s["status"] in ("FAIL", "ERROR") for s in studies):
        status = "FAIL"
    elif all(s["status"] == "PASS" for s in studies):
        status = "PASS"
    else:
        status = "PENDING"
    return {"status": status, "studies": studies}
