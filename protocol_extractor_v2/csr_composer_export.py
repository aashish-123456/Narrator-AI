"""Prepare CSR Composer exports to match build_reference_csr.py (full ICH E3 CSR).

Workflow defaults follow the Nov 9 / phase-36 reference path (auto TLF routing, Step 1 →
Build CSR). **Section population rules are not rolled back** — Nov 14+ export fixes
(§9.3.1/9.3.2 criteria, §11.3/11.4/11.5.6, §9.8.1, integrity/normalize in ``csr_export``)
remain in effect for every build.
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable
from csr_exc import swallow


def refresh_eligibility_on_page(page, proto_result) -> None:
    """§9.3.1 / §9.3.2 need protocol-backed criteria when title-page fields are empty."""
    if page is None or proto_result is None:
        return
    try:
        import csr_builder as cb

        inc = getattr(page, "inclusion", None)
        exc = getattr(page, "exclusion", None)
        need_inc = not (inc and getattr(inc, "filled", False) and (inc.value or "").strip())
        need_exc = not (exc and getattr(exc, "filled", False) and (exc.value or "").strip())
        if need_inc or need_exc:
            n_inc, n_exc = cb._extract_criteria(proto_result, use_llm=False)
            if need_inc and n_inc is not None:
                page.inclusion = n_inc
            if need_exc and n_exc is not None:
                page.exclusion = n_exc
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")


def ensure_sap_session(session, sap_doc) -> list:
    """SAP → §9.5.1 items (same as Composer content build)."""
    if sap_doc is None:
        return session.get("csr_sap_951") or []
    if not session.get("csr_sap_built"):
        try:
            import csr_assembly as ca

            session["csr_sap_951"] = ca.sap_analysis_items(sap_doc)
            session["csr_sap_built"] = True
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_composer_export")
    return session.get("csr_sap_951") or []


def ensure_abbreviations(session, pkg_docs: list) -> list:
    if session.get("csr_abbr"):
        return session["csr_abbr"]
    docs = [d.get("result") for d in pkg_docs if d.get("result") is not None]
    if not docs:
        return []
    try:
        import csr_assembly as ca

        rows = ca.abbreviations_table(docs)
        session["csr_abbr"] = rows
        return rows
    except Exception:
        return []


def enrolling_centres_item(pkg_docs: list, tlf_items: list):
    for it in tlf_items or []:
        if re.search(r"enrol|enrolling\s+cent", it.name or "", re.I):
            return it
    tlf_res = next((d.get("result") for d in pkg_docs if d.get("kind") == "tlf"), None)
    proto = next((d.get("result") for d in pkg_docs if d.get("kind") == "protocol"), None)
    if tlf_res is None and proto is not None:
        try:
            import study_package_gate as spg

            tlf_res = spg.embedded_tlf_view(proto, getattr(proto, "document_id", "DOC"))
        except Exception:
            tlf_res = None
    if tlf_res is None:
        return None
    try:
        import csr_assembly as ca

        return ca.enrolling_centres(tlf_res)
    except Exception:
        return None


def section_bundles_for_export(page, tlf_items, figures, session, rag_bundles=None) -> dict:
    bundles: dict = {}
    try:
        import csr_speed as cs
        import evidence_router as er

        study_ctx = getattr(page, "study_context", None) if page is not None else None
        figs = figures or []

        def _sec9():
            return er.build_section9_bundles(tlf_items, figs, study_ctx=study_ctx)

        def _sec12():
            return er.build_section12_bundles(tlf_items, figs, study_ctx=study_ctx)

        def _sec115():
            return {"11.5": er.build_section_11_5_bundle(tlf_items, figs, study_ctx=study_ctx)}

        bundles = cs.run_bundle_tasks([
            ("9", _sec9),
            ("12", _sec12),
            ("11.5", _sec115),
        ])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")
    for k, v in (session.get("section_bundles") or {}).items():
        if v:
            bundles[k] = v
    if rag_bundles:
        for k, v in rag_bundles.items():
            if v:
                bundles[k] = v
    return bundles


def refresh_sec5_sec6(
    session,
    proto_result,
    page,
    sec5_subs,
    sec6_subs,
    personnel,
):
    """§5 / §6 structured subs + personnel — same extractions as CLI reference build."""
    if proto_result is None or page is None:
        return sec5_subs, sec6_subs, personnel
    import csr_sections_56 as s56

    if not sec5_subs:
        try:
            sec5_subs = s56.extract_section5_subs(proto_result, page, use_llm=False)
            session["csr_sec5_subs"] = sec5_subs
        except Exception:
            sec5_subs = sec5_subs or []
    if not personnel:
        try:
            personnel = s56.extract_section6_personnel(page, proto_result)
        except Exception:
            personnel = personnel or {}
    if not sec6_subs and not session.get("csr_sec6_subs"):
        try:
            s56.populate_sec56_session(
                session, proto_result, page,
                doc_id=getattr(proto_result, "document_id", "") or "")
            sec6_subs = session.get("csr_sec6_subs") or sec6_subs
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_composer_export")
    return sec5_subs, sec6_subs, personnel


def refresh_sec981(session, proto_result, page, sec981: str) -> str:
    if (sec981 or "").strip():
        return sec981
    try:
        import csr_builder as cb

        sec981 = cb.extract_sec981_protocol_text(proto_result, title_page=page) or ""
        if sec981.strip():
            session["csr_sec981"] = sec981
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")
    return sec981


def apply_reference_build_env(session=None) -> str:
    """Defaults for a reference-style CSR (Deucrictibant / PHA022121-C306 path)."""
    import csr_speed as cs

    return cs.apply_build_env(session=session)


def prepare_reference_csr_export(
    session,
    *,
    page,
    pkg_docs: list,
    tlf_items,
    figures,
    synopsis,
    objectives,
    soa,
    sap_doc,
    sap_951,
    sec981,
    centres,
    sec5_subs,
    sec6_subs,
    personnel,
    abbr_rows,
    rag_bundles=None,
) -> dict[str, Any]:
    """Mutates session/page where needed; returns refreshed fields for fill_template."""
    proto_result = next(
        (d.get("result") for d in pkg_docs if d.get("kind") == "protocol"), None)
    apply_reference_build_env(session)
    refresh_eligibility_on_page(page, proto_result)
    sap_951 = ensure_sap_session(session, sap_doc) or sap_951
    abbr_rows = ensure_abbreviations(session, pkg_docs) or abbr_rows
    centres = centres or enrolling_centres_item(pkg_docs, tlf_items)
    sec5_subs, sec6_subs, personnel = refresh_sec5_sec6(
        session, proto_result, page, sec5_subs, sec6_subs, personnel)
    sec981 = refresh_sec981(session, proto_result, page, sec981 or "")
    section_bundles = section_bundles_for_export(
        page, tlf_items, figures, session, rag_bundles)
    return {
        "sap_951": sap_951,
        "abbr_rows": abbr_rows,
        "centres": centres,
        "sec5_subs": sec5_subs,
        "sec6_subs": sec6_subs,
        "personnel": personnel,
        "sec981": sec981,
        "section_bundles": section_bundles,
        "protocol_result": proto_result,
    }


def run_csr_word_export(
    session,
    *,
    slug: str,
    page,
    pkg_docs: list,
    tlf_items,
    figures,
    synopsis,
    objectives,
    soa,
    sap_doc,
    sap_951,
    sap_url: str = "",
    sec5: str = "",
    sec6: str = "",
    sec912: str = "",
    sec981: str = "",
    centres=None,
    sec945: str = "",
    sec5_subs=None,
    sec6_subs=None,
    personnel=None,
    signatures=None,
    composition=None,
    comp_version=None,
    section95_model=None,
    abbr_rows=None,
    manual_fill=None,
    package_confirmations=None,
    use_composition: bool = False,
    log: Callable[[str], None] | None = None,
    progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """Word CSR export (Step 3). Safe to run in ``csr_ui_jobs`` background thread."""
    import shutil
    import tempfile
    from datetime import datetime
    from pathlib import Path

    import csr_build_timing as cbt
    import csr_export as ce
    import csr_phase37_bridge as p37
    import csr_speed as cs

    timer = cbt.BuildTimer("CSR Word export")
    p37_rec = p37.begin_session_recorder(session, "CSR Word export")

    def _log(msg: str) -> None:
        if log:
            log(msg)

    def _prog(frac: float, msg: str = "") -> None:
        if progress:
            progress(frac, msg or "Working…")

    _prog(0.02, "Preparing Word export…")
    cs.apply_build_env(session=session)
    timer.mark("env_parallel", workers=cs.table_worker_cap())
    p37.sync_mark(p37_rec, timer, role="export")
    _log("Workers: " + ", ".join(f"{k}={v}" for k, v in timer.worker_env().items()))
    outdir = tempfile.mkdtemp(prefix="csr_export_")
    _rag_bundles, _rag_nar, _rag_report = None, None, None
    try:
        import csr_rag_bridge as bridge

        if bridge.enabled() and os.environ.get("CSR_RAG_BRIDGE", "0").strip().lower() in (
            "1", "true", "yes", "on",
        ):
            _prog(0.05, "RAG selection layer…")
            _piped = bridge.run_pipeline(pkg_docs)
            _rag_bundles = bridge.build_section_bundles(_piped["result"], _piped["rows"], tlf_items)
            _rag_nar = bridge.rag_narratives(_piped["result"])
            _rag_report = bridge.selection_report(_piped["result"])
            session["csr_rag_report"] = {
                "retrieval": _piped["result"].get("retrieval"),
                "signal_provider": _piped["result"].get("signal_provider"),
                "sections": _rag_report,
            }
    except Exception as exc:
        # Name the actual cause (e.g. the missing module) and keep the full traceback on disk, so a
        # "ModuleNotFoundError" is diagnosable instead of an anonymous type name.
        _why = (getattr(exc, "name", None) or str(exc) or "").strip()
        _log(f"RAG unavailable ({type(exc).__name__}: {_why[:160]}); evidence-router only.")
        try:
            import time
            import traceback as _tb_rag
            _rag_log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "csr_tool", "_rag_error.log")
            with open(_rag_log, "a", encoding="utf-8") as _fh_rag:
                _fh_rag.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n{_tb_rag.format_exc()}")
        except Exception:
            pass
    timer.mark("rag_optional")
    p37.sync_mark(p37_rec, timer, role="export")

    _prep = prepare_reference_csr_export(
        session,
        page=page,
        pkg_docs=pkg_docs,
        tlf_items=tlf_items,
        figures=figures,
        synopsis=synopsis,
        objectives=objectives,
        soa=soa,
        sap_doc=sap_doc,
        sap_951=sap_951,
        sec981=sec981,
        centres=centres,
        sec5_subs=sec5_subs,
        sec6_subs=sec6_subs,
        personnel=personnel,
        abbr_rows=abbr_rows,
        rag_bundles=_rag_bundles,
    )
    sap_951 = _prep["sap_951"]
    abbr_rows = _prep["abbr_rows"]
    centres = _prep["centres"]
    sec5_subs = _prep["sec5_subs"]
    sec6_subs = _prep["sec6_subs"]
    personnel = _prep["personnel"]
    sec981 = _prep["sec981"]
    _export_bundles = _prep["section_bundles"]
    _comp_out = composition if use_composition else None
    _comp_ver = comp_version if use_composition else None
    timer.mark("prep_bundles")
    p37.sync_mark(p37_rec, timer, role="export")

    import csr_tlf_placement_audit as _tlf_aud

    _q_pre = _tlf_aud.preflight_tlf_quarantine(
        tlf_items, page, pkg_docs, package_confirmations)
    if _q_pre and len(tlf_items or []) > 0:
        _msg = (
            f"TLF export blocked: { _q_pre['count']} table(s) would be quarantined "
            f"(package { _q_pre.get('package_status')}). "
            f"{_q_pre.get('action', '')}")
        _log(_msg)
        _block = os.environ.get("CSR_BLOCK_TLF_QUARANTINE", "1").strip().lower() not in (
            "0", "false", "no", "off")
        if _block:
            raise RuntimeError(_msg)

    _prog(0.12, "Filling Word template (sections → TLF → figures)…")

    def _word_phase(label: str, frac: float) -> None:
        _log(label if label.startswith("Writing:") else f"Word: {label}")
        _prog(max(0.12, min(0.90, float(frac))), label[:96])

    _pdf_on = session.get("csr_export_pdf_during_word")
    if _pdf_on is None:
        _pdf_on = os.environ.get("CSR_EXPORT_PDF", "0").strip().lower() in (
            "1", "true", "yes", "on",
        )

    # Detect multi-protocol plans BEFORE running fill_template so a composite PDF containing
    # >=2 protocol versions does not waste an entire redundant Word export pass before building
    # each version-aligned CSR below.
    _plans: list[dict] = []
    try:
        import study_package_gate as spg

        _proto_doc = next((d for d in pkg_docs if d.get("kind") == "protocol"), None)
        _raw_pb = session.get("csr_raw_protocol_bytes")
        if not _raw_pb and _proto_doc:
            _raw_pb = getattr(_proto_doc.get("result"), "pdf_bytes", None)
        if _raw_pb:
            _plans = spg.plan_csr_builds_from_docs(pkg_docs, combined_protocol_bytes=_raw_pb)
            if len(_plans) < 2:
                _plans = spg.plan_csr_builds(_raw_pb)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")
        _plans = []

    _multi_out: dict[str, Any] = {}
    if len(_plans) >= 2:
        import csr_multi_build as mb

        _labels = [p["label"] for p in _plans]
        _export_kw = {
            "sap_url": sap_url,
            "abbr_rows": abbr_rows,
            "sec912": sec912,
            "sec981": sec981,
            "centres": centres,
            "sec945": sec945,
            "signatures": signatures,
            "composition": _comp_out,
            "figures": figures,
            "section95_model": section95_model,
            "section_bundles": _export_bundles,
            "rag_narratives": _rag_nar,
            "package_confirmations": package_confirmations or [],
            "manual_fill": manual_fill,
            "_latest_label": _labels[-1] if _labels else "",
        }
        res = None
        for _pi, _plan in enumerate(_plans):
            _prog(0.15 + 0.70 * (_pi / max(1, len(_plans))), f"Building CSR ({_plan['label']})…")
            _plan_kw = dict(_export_kw)
            _plan_kw["_other_labels"] = [x for x in _labels if x != _plan["label"]]
            _built = mb.build_one_csr_from_plan(
                _plan,
                slug=slug,
                outdir=outdir,
                template=ce.DEFAULT_TEMPLATE,
                export_kwargs=_plan_kw,
            )
            _vres = _built["export"]
            _vlab = _built["label"]
            _multi_out[_vlab] = {
                "docx": open(_vres["docx"], "rb").read() if _vres.get("docx") else None,
                "pdf": open(_vres["pdf"], "rb").read() if _vres.get("pdf") else None,
                "slug": _built["slug"],
                "label": _vlab.title(),
                "placed": _vres.get("placed", []),
                "missing": _vres.get("missing", []),
                "pairing_notes": _built.get("pairing_notes", ""),
                "tlf_count": _built.get("tlf_count", 0),
                "validation": None,
            }
            res = _vres  # latest protocol plan drives primary download/summary
    else:
        res = ce.fill_template(
            ce.DEFAULT_TEMPLATE, page, tlf_items, f"{slug}_CSR", outdir,
            sap_951=sap_951, sap_doc=sap_doc, sap_url=sap_url, abbr_rows=abbr_rows,
            synopsis=synopsis, sec5=sec5, sec6=sec6, objectives=objectives, soa=soa,
            sec912=sec912, sec981=sec981, centres=centres, sec945=sec945,
            sec5_subs=sec5_subs, sec6_subs=sec6_subs, personnel=personnel,
            signatures=signatures, composition=_comp_out, figures=figures,
            section95_model=section95_model,
            section_bundles=_export_bundles, rag_narratives=_rag_nar,
            package_docs=pkg_docs, package_confirmations=package_confirmations or [],
            manual_fill=manual_fill,
            export_pdf=bool(_pdf_on),
            on_build_phase=_word_phase,
            export_timer=timer,
        )
    if not res or not res.get("docx"):
        raise RuntimeError("Export finished but no .docx path was returned — Word save may have failed.")
    _tlf_report = _tlf_aud.audit_export_placement(tlf_items, res, study_label=slug)
    for _issue in _tlf_report.get("issues") or []:
        _log(f"TLF audit: {_issue}")
    _wp = res.get("word_profile") or {}
    timer.mark(
        "word_fill_template",
        placed=len(res.get("placed") or []),
        tlf_insert_count=res.get("tlf_insert_count"),
        tlf_items_in=res.get("tlf_items_in"),
        tlf_html_s=_wp.get("tlf_html_s"),
        tlf_insert_s=_wp.get("tlf_insert_s"),
        insert_file_s=_wp.get("insert_file_s"),
        tlf_html_cache_hit=_wp.get("tlf_html_cache_hit"),
    )
    p37.sync_mark(p37_rec, timer, role="export")

    _prog(0.92, "Reading export and copying to Downloads…")
    _build_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    doc_bytes = open(res["docx"], "rb").read() if res.get("docx") else None
    pdf_bytes = open(res["pdf"], "rb").read() if res.get("pdf") else None
    _pdf_job = None
    if res.get("docx") and not pdf_bytes:
        try:
            _pdf_job = ce.start_pdf_render(res["docx"])
        except Exception:
            _pdf_job = None

    download_path = ""
    _partial_tag = ""
    if res.get("partial"):
        # Dec-28: Word crashed on every attempt; fill_template delivered the mid-build checkpoint.
        _partial_tag = "_PARTIAL"
        _log(f"WARNING: Word crashed ({res.get('export_error', '')}). Delivered the checkpoint document "
             f"saved at '{res.get('partial_stage', '')}' — content is complete up to that stage; the TOC "
             "needs an update in Word (right-click TOC → Update Field). To get the full document without "
             "rebuilding: python csr_tool/reexport_last_build.py")
    try:
        _dl = Path.home() / "Downloads" / f"{slug}_CSR_{_build_tag}{_partial_tag}.docx"
        shutil.copy2(res["docx"], _dl)
        download_path = str(_dl)
    except OSError as copy_exc:
        _log(f"Copy to Downloads failed: {copy_exc}")
    timer.mark("copy_downloads")
    p37.sync_mark(p37_rec, timer, role="export")

    validation: dict[str, Any] = {}
    validation_md = ""
    try:
        import csr_section_validation as vld

        _vr = vld.validate_content_build(
            page, tlf_items=tlf_items, objectives=objectives, synopsis=synopsis,
            sec5_subs=sec5_subs, personnel=personnel,
            export_placed=res.get("placed"), export_missing=res.get("missing"),
            study_label=slug,
        )
        validation = _vr.to_dict()
        validation_md = vld.format_report_md(_vr)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")
    timer.mark("validation")
    p37.sync_mark(p37_rec, timer, role="export")

    payload: dict[str, Any] = {
        "csr_export": {
            "docx": doc_bytes,
            "pdf": pdf_bytes,
            "docx_path": res.get("docx"),
            "pdf_job": _pdf_job,
            "placed": res.get("placed", []),
            "missing": res.get("missing", []),
            "slug": slug,
            "build_tag": _build_tag,
            "comp_version": _comp_ver,
            "legacy_routing": not use_composition,
            "partial": bool(res.get("partial")),
            "partial_stage": res.get("partial_stage", ""),
            "export_error": res.get("export_error", ""),
        },
        "csr_section_validation": validation,
        "csr_section_validation_md": validation_md,
        "download_path": download_path,
        "tlf_placement_audit": _tlf_report,
        "tlf_placement_audit_md": _tlf_aud.format_report_md(_tlf_report),
    }

    if _multi_out and len(_plans) >= 2:
        payload["csr_multi_exports"] = _multi_out
        payload["csr_build_plans"] = [
            {k: v for k, v in p.items() if k not in ("protocol_bytes", "sap_bytes", "tlf_bytes")}
            for p in _plans
        ]
    timer.mark("multi_protocol_optional")
    p37.sync_mark(p37_rec, timer, role="export")
    _prog(1.0, "CSR Word export finished.")
    for line in timer.summary_lines():
        _log(line)
    timing = timer.to_dict()
    session["csr_export_timing"] = timing
    try:
        cbt.write_report(timer)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_composer_export")
    p37_dir = p37.finish_session_recorder(p37_rec, timer, session, role="export")
    if p37_dir is not None:
        _log(f"Phase 37 telemetry: {p37_dir}")
        payload["phase37_build_dir"] = str(p37_dir)
    payload["build_timing"] = timing
    payload["build_timing_md"] = timer.summary_md()
    manifest = session.get("csr_e2e_manifest") or {}
    if manifest:
        payload["e2e_manifest"] = manifest
    return payload