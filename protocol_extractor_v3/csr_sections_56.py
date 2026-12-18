"""CSR §5 Ethics and §6 Personnel — protocol extraction with manual fallbacks.

When the protocol contains Appendix 10.1 (or equivalent) ethics content, sub-section
bodies and key personnel rows are pre-filled on build. Empty fields stay editable in
the UI for manual completion.
"""
from __future__ import annotations

import os
import re
import uuid
from typing import Any

import csr_builder
import csr_export
from csr_exc import swallow

# Must match pdf_extractor_ui._SEC5_SEED order and titles.
SEC5_SEED_TITLES = (
    "Independent Ethics Committee Approval",
    "Ethical Conduct of the Study",
    "Patient Information and Consent",
    "Regulatory Approval",
)

_MANUAL_EC_TABLE = (
    "[To be completed — per-site independent ethics committee / IRB approval dates "
    "and Table I from study records]"
)

# Shredded SoA / table OCR lines must not appear in §5 narrative (patch §C).
_RE_SHREDDED_LINE = re.compile(
    r"^\s*\|.*\|.*\|"
    r"|Informed Consent\s+[Xx]\s*\|"
    r"|Reconsent\s+[xX]\s*\|"
    r"|Genetic sample\s+Informed Consent"
    r"|^\s*\|?\s*V\d+\s*\|"
    r"|^\s*\|\s*Screening\s*\|",
    re.I,
)

# §5.2 standards only — submission/amendment/process belongs in §5.1 (patch §A).
_RE_52_EXCLUDE = re.compile(
    r"\b(submitted to an IRB|submitted to an IEC|IEC/IRB approval before|"
    r"protocol amendments will require|annual status|investigator.*responsible|"
    r"safety notifications to the)\b",
    re.I,
)

_PAT_1011 = [
    re.compile(r"^Regulatory and Ethical Considerations$", re.I),
    re.compile(r"^10\.1\.1\b", re.I),
    re.compile(r"^(?:15\.?\s*)?ETHICS\b", re.I),
    re.compile(r"^(?:15\.1\s*)?ETHICAL\s+CONDUCT\b", re.I),
    re.compile(r"^(?:17\.?\s*)?REGULATORY\s+REQUIREMENTS\b", re.I),
    re.compile(r"^(?:16\.?\s*)?ETHICS\s+AND\s+GOOD\s+CLINICAL\s+PRACTICE\b", re.I),
    re.compile(r"^(?:17\.1\s*)?COMPLIANCE\s+STATEMENT\b", re.I),
    re.compile(r"^(?:17\.2\s*)?ETHICS\s+COMMITTEE\b", re.I),
    re.compile(r"^Ethical\s+Conduct\b", re.I),
    re.compile(r"^Ethics\s+Committee\b", re.I),
]
_PAT_CONSENT = [
    re.compile(r"^Informed Consent Process\b", re.I),
    re.compile(r"^Written Informed Consent\b", re.I),
    re.compile(r"^Patient Information and Consent\b", re.I),
    re.compile(r"^Subject Information and Consent\b", re.I),
    re.compile(r"^Consent Procedures?\b", re.I),
]


def _new_sub(title: str, body: str = "", *, source: str = "protocol") -> dict:
    return {
        "id": uuid.uuid4().hex[:8],
        "title": title,
        "body": body,
        "children": [],
        "source": source,
    }


def _has_text_layer(result) -> bool:
    return csr_builder._has_text_layer(result)


def _ethics_windows(result) -> tuple[str, str]:
    """(10.1.1 regulatory/ethical text, informed-consent section text)."""
    if not _has_text_layer(result):
        return "", ""
    w1011, _, _ = csr_builder._section_window(result, _PAT_1011, strong=False, allow_sub=True)
    wcons, _, _ = csr_builder._section_window(result, _PAT_CONSENT, strong=False, allow_sub=True)
    return (w1011 or "").strip(), (wcons or "").strip()


def _scrub_shredded_fragments(text: str) -> str:
    lines = []
    for ln in (text or "").splitlines():
        if _RE_SHREDDED_LINE.search(ln):
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def _strip_section_heading(text: str) -> str:
    lines = (text or "").splitlines()
    if not lines:
        return ""
    first = lines[0].strip()
    if re.match(r"^\d+(?:\.\d+)*\.?\s+\S", first):
        lines = lines[1:]
    return "\n".join(lines).strip()


def _split_blocks(text: str) -> list[str]:
    """Split text into blocks using numbered sub-headings, bullets, or double newlines."""
    raw = [b.strip() for b in re.split(r"\n(?=\d+(?:\.\d+)*\.?\s+[A-Za-z])|\n(?=[•\u2022\u00b7\u25aa\u25cf\u2013\u2014\-]|(?:\d+\.))|\n\s*\n", text or "") if b.strip()]
    return raw if raw else ([text.strip()] if (text or "").strip() else [])


def _clean_block_text(blk: str) -> str:
    lines = (blk or "").strip().splitlines()
    if lines and re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Za-z]", lines[0].strip()):
        lines = lines[1:]
    cleaned = []
    for l in lines:
        s = l.strip()
        if s:
            s = re.sub(r"^[•\u2022\u00b7\u25aa\u25cf\u2013\u2014\-]\s*", "", s)
            if s:
                cleaned.append(s)
    return " ".join(cleaned)


def _shift_modal_verbs(text: str) -> str:
    """Convert prospective protocol obligations into past clinical study narrative."""
    shifts = [
        (r"\bwill be conducted\b", "was conducted"),
        (r"\bshould completely inform\b", "completely informed"),
        (r"\bshould be informed\b", "were informed"),
        (r"\bConsent form must be IRB/IEC approved\b", "The consent form was IRB/IEC approved"),
        (r"\bmust be IRB/IEC approved\b", "was IRB/IEC approved"),
        (r"\bwill be provided\b", "was provided"),
        (r"\bmust be signed, name filled in and personally dated\b", "was signed, named, and dated"),
        (r"\bmust be signed\b", "was signed"),
        (r"\bwill be submitted\b", "were submitted"),
        (r"\bmust provide\b", "provided"),
        (r"\bwill be made in writing\b", "was made in writing"),
        (r"\bmust be approved\b", "were approved"),
        (r"\bwill start upon the receipt\b", "started upon receipt"),
    ]
    res = text
    for pat, repl in shifts:
        res = re.sub(pat, repl, res, flags=re.I)
    return res


def extract_ethics_committee_table_rows(result) -> list[tuple[str, str, str]]:
    """Supplement / protocol table: Country | Ethics committee name | Approval number(s)."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return []
    try:
        import fitz
    except Exception:
        return []
    rows_out: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
        for pi in range(doc.page_count):
            try:
                tabs = doc[pi].find_tables().tables
            except Exception:
                tabs = []
            for tb in tabs:
                data = tb.extract() or []
                if not data:
                    continue
                hdr = " ".join(str(c or "") for c in data[0]).lower()
                if "country" not in hdr or "ethics committee" not in hdr:
                    continue
                for r in data[1:]:
                    cells = [
                        re.sub(r"\s+", " ", (c or "").replace("\n", " ")).strip()
                        for c in r
                    ]
                    if len(cells) < 3:
                        continue
                    country, name, apnum = cells[0], cells[1], cells[2]
                    if not country or country.upper() == "N/A":
                        if name.upper() == "N/A":
                            continue
                    key = (country.lower(), name[:60].lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    rows_out.append((country, name, apnum))
        doc.close()
    except Exception:
        return rows_out
    return rows_out


def ethics_committee_table_english(result, *, use_llm: bool = True) -> str:
    """English text for CSR Table I 'Ethics committee' cell (names translated, numbers kept)."""
    rows = extract_ethics_committee_table_rows(result)
    if not rows:
        return ""
    import json

    if use_llm:
        try:
            import csr_llm_json

            payload = [
                {"country": a, "committee": b, "approval": c}
                for a, b, c in rows
            ]
            data, _err = csr_llm_json.ask_json(
                system=(
                    "You prepare English text for a Clinical Study Report Table I "
                    "'Ethics committee' cell. Translate committee names to English; "
                    "keep country names and approval numbers exactly as given. "
                    "Reply with one JSON object only."
                ),
                prompt=(
                    "Format one line per country for Word table paste:\n"
                    "Country — English name of ethics committee/IRB (approval number(s)).\n"
                    "If multiple committees in one country, separate with '; '.\n\n"
                    f"Rows:\n{json.dumps(payload, ensure_ascii=False)[:14000]}\n\n"
                    'Return {"text": "..."}'
                ),
                max_tokens=3500,
                retries=2,
            )
            if isinstance(data, dict):
                txt = (data.get("text") or data.get("english") or "").strip()
                if txt:
                    if "\n" not in txt and ";" in txt:
                        txt = re.sub(r"\s*;\s*", "\n", txt)
                    if txt.count("\n") >= 1:
                        return txt
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_sections_56")
    lines: list[str] = []
    for country, name, apnum in rows:
        name_en = _ensure_english_ethics(name, use_llm=use_llm)
        apnum = apnum or "N/A"
        lines.append(f"{country} — {name_en} ({apnum})")
    return "\n".join(lines)


def _iec_approval_body(w1011: str) -> str:
    if not w1011:
        return "Not available"
    body = _strip_section_heading(w1011)
    chunks: list[str] = []
    for blk in _split_blocks(body):
        p = _clean_block_text(blk)
        if not p or "DECLARATION OF HELSINKI" in p.upper() or blk.strip().startswith("17.1"):
            continue
        if _is_abbrev_glossary(p):
            continue                                   # abbreviations list, not ethics content
        if re.search(r"\b(IRB|IEC|ethics committee|institutional review)\b", p, re.I):
            iec_sents = [s.strip() for s in re.split(r"(?<=[.;])\s+", p)
                         if re.search(r"\b(IRB|IEC|ethics committee|institutional review|approval|approved)\b", s, re.I)]
            if iec_sents:
                chunks.append(_shift_modal_verbs(" ".join(iec_sents[:4])))
    if chunks:
        return "\n\n".join(chunks[:1]).strip()
    return "Not available"


_ABBR_GLOSSARY_RE = re.compile(r"\b[A-Z][A-Z0-9/]{1,6}\b\s+[A-Z][a-z]+")


def _is_abbrev_glossary(p: str) -> bool:
    """True when a block is really an abbreviations list ('ESGE European... FU Follow-Up GCP Good
    Clinical Practice ...') -- many ACRONYM-then-Word pairs -- not ethics prose."""
    return len(_ABBR_GLOSSARY_RE.findall(p or "")) >= 4


def _ethical_conduct_body(w1011: str) -> str:
    if not w1011:
        return "Not available"
    body = _strip_section_heading(w1011)
    chunks: list[str] = []
    for blk in _split_blocks(body):
        p = _clean_block_text(blk)
        if not p or _is_abbrev_glossary(p):
            continue
        if re.search(
            r"\b(Declaration of Helsinki|ICH|GCP|Good Clinical Practice|Schedule Y|ISO 14155|ethical principles|CIOMS)\b",
            p,
            re.I,
        ):
            sents = [s.strip() for s in re.split(r"(?<=[.;])\s+", p) if s.strip()]
            valid = [s for s in sents if not _RE_52_EXCLUDE.search(s)]
            if valid:
                chunks.append(_shift_modal_verbs(" ".join(valid)))
            elif not _RE_52_EXCLUDE.search(p):
                chunks.append(_shift_modal_verbs(p))
    if chunks:
        return "\n\n".join(chunks[:2]).strip()
    return "Not available"


def _consent_body(wcons: str) -> str:
    if not wcons:
        return "Not available"
    body = _strip_section_heading(wcons)
    body = _scrub_shredded_fragments(body)
    paras = []
    for para in re.split(r"\n\s*\n", body):
        p = _clean_block_text(para)
        if p:
            paras.append(_shift_modal_verbs(p))
    res = "\n\n".join(paras).strip()
    if res:
        res = re.sub(r"\binformed consent\b", "Informed Consent", res)
    return res if res else "Not available"


def _registry_lines(result, title_page) -> list[str]:
    meta = getattr(result, "metadata", None) or {}
    lines: list[str] = []
    proto = ""
    if title_page is not None:
        proto = (title_page.get("protocol").value or "").strip()
    if proto:
        lines.append(f"Protocol: {proto}")
    for mk, label in (
        ("ind_number", "IND"),
        ("eudract_number", "EudraCT"),
        ("nct_number", "NCT"),
    ):
        v = (meta.get(mk) or "").strip()
        if v:
            lines.append(f"{label}: {v}")
    return lines


def _regulatory_body(w1011: str, result, title_page) -> str:
    ids = _registry_lines(result, title_page)
    parts: list[str] = []
    if w1011:
        body = _strip_section_heading(w1011)
        reg_sents: list[str] = []
        for blk in _split_blocks(body):
            p = _clean_block_text(blk)
            if "DECLARATION OF HELSINKI" in p.upper() or blk.strip().startswith("17.1"):
                continue
            if re.search(r"\b(DCGI|competent authority|regulatory authority|FDA|21 CFR)\b", p, re.I):
                sents = [s.strip() for s in re.split(r"(?<=[.;])\s+", p)
                         if re.search(r"\b(DCGI|competent authority|regulatory authority|FDA|approval|submitted)\b", s, re.I)]
                if sents:
                    reg_sents.extend(sents)
        if reg_sents:
            seen = set()
            uniq = []
            for s in reg_sents:
                if s.lower() not in seen:
                    seen.add(s.lower())
                    uniq.append(s)
            parts.append(_shift_modal_verbs(" ".join(uniq[:2])))
    if ids:
        parts.append("\n".join(ids))
    res = "\n\n".join(parts).strip()
    return res if res else "Not available"


def _looks_non_english(text: str) -> bool:
    if not (text or "").strip():
        return False
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    non_ascii = sum(1 for c in letters if ord(c) > 127)
    return non_ascii / max(1, len(letters)) > 0.12


def _ensure_english_ethics(text: str, *, use_llm: bool = True) -> str:
    """Translate non-English ethics prose to English (protocol facts unchanged)."""
    t = (text or "").strip()
    if not t or t.lower() == "not available" or not _looks_non_english(t):
        return t
    if not use_llm:
        return t
    try:
        import csr_llm_json

        data, _err = csr_llm_json.ask_json(
            system=(
                "You translate clinical-regulatory text into clear English for a CSR Section 5. "
                "Keep study facts, names, and numbers accurate. Reply with one JSON object only."
            ),
            prompt=(
                "Translate the following ethics/regulatory text into English. "
                'Return {"english": "..."}.\n\n'
                + t[:12000]
            ),
            max_tokens=2000,
            retries=1,
        )
        if isinstance(data, dict):
            out = (data.get("english") or data.get("text") or "").strip()
            if out:
                return out
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_sections_56")
    return t


def _enrich_section5_llm(
    subs: list[dict],
    result,
    title_page=None,
    *,
    use_llm: bool = True,
) -> list[dict]:
    """English §5.1–5.4 narratives from protocol (template boilerplate stays in Word)."""
    if not use_llm or not subs:
        return subs
    w1011, wcons = _ethics_windows(result)
    if not (w1011 or wcons).strip():
        return subs
    try:
        import csr_llm_json

        reg = "\n".join(_registry_lines(result, title_page))
        data, _err = csr_llm_json.ask_json(
            system=csr_llm_json.sections_1_2_system(
                "Populate CSR Section 5.1–5.4 in English only, past tense where reporting conduct."
            ),
            prompt=(
                "Using ONLY the protocol excerpts below, draft four English prose blocks for "
                "ICH E3 Section 5. Do not duplicate content across blocks.\n"
                "- iec_approval (5.1): EC/IRB submission and approval process; per-site details "
                "may note they appear in Table I.\n"
                "- ethical_conduct (5.2): Declaration of Helsinki / ICH-GCP standards ONLY "
                "(no submission/amendment process — that belongs in 5.1).\n"
                "- consent (5.3): informed consent process only (no schedule-of-assessments table text).\n"
                "- regulatory (5.4): competent authorities and registry identifiers when stated.\n\n"
                f"Regulatory identifiers from metadata:\n{reg or '(none)'}\n\n"
                f"Ethics / regulatory protocol section:\n{(w1011 or '')[:9000]}\n\n"
                f"Informed consent section:\n{(wcons or '')[:6000]}\n\n"
                'Return JSON keys: iec_approval, ethical_conduct, consent, regulatory '
                "(strings or null if not in protocol)."
            ),
            max_tokens=2800,
            retries=2,
        )
        if not isinstance(data, dict):
            return subs
        key_map = (
            ("iec_approval", 0),
            ("ethical_conduct", 1),
            ("consent", 2),
            ("regulatory", 3),
        )
        out = [dict(n) for n in subs]
        for jkey, idx in key_map:
            if idx >= len(out):
                continue
            raw = data.get(jkey)
            if not isinstance(raw, str) or not raw.strip():
                continue
            val = _shift_modal_verbs(" ".join(raw.split()))
            val = _ensure_english_ethics(val, use_llm=False)
            if val and val.lower() not in ("not available", "null", "none"):
                if re.search(r"\[to be entered|\[planned", val, re.I):
                    continue
                out[idx]["body"] = val
                out[idx]["source"] = "protocol"
        return out
    except Exception:
        return subs


def extract_section5_subs(result, title_page=None, *, use_llm: bool | None = None) -> list[dict]:
    """Tree nodes for §5 (top-level 5.1–5.4), bodies from protocol when found."""
    import os

    if use_llm is None:
        use_llm = os.environ.get("CSR_SEC5_USE_LLM", "1").strip().lower() in ("1", "true", "yes")
    w1011, wcons = _ethics_windows(result)
    bodies = (
        _iec_approval_body(w1011),
        _ethical_conduct_body(w1011),
        _consent_body(wcons),
        _regulatory_body(w1011, result, title_page),
    )
    subs = []
    for title, body in zip(SEC5_SEED_TITLES, bodies):
        b = _ensure_english_ethics((body or "").strip(), use_llm=use_llm)
        if not b or b.startswith("[") or "to be completed" in b.lower():
            b = "Not available"
        subs.append(_new_sub(title, b))
    subs = _enrich_section5_llm(subs, result, title_page, use_llm=use_llm)
    ec_rows = extract_ethics_committee_table_rows(result)
    ec_en = ethics_committee_table_english(result, use_llm=use_llm)
    if subs:
        if ec_rows:
            subs[0]["ethics_committee_rows"] = ec_rows
        if ec_en:
            subs[0]["ethics_committee_table"] = ec_en
    for node in subs:
        b = _ensure_english_ethics(node.get("body") or "", use_llm=use_llm)
        b = re.sub(r"^\[PLANNED[^\]]*\]\s*", "", b, flags=re.I).strip()
        b = re.sub(r"^\[to be entered[^\]]*\]\s*", "", b, flags=re.I).strip()
        if not b:
            b = "Not available"
        node["body"] = b
    try:
        import csr_section_integrity as _si
        return _si.repair_sec5_subs(subs)
    except Exception:
        return subs


def extract_section5_subs_with_title_page(result, title_page, *, use_llm: bool | None = None) -> list[dict]:
    return extract_section5_subs(result, title_page, use_llm=use_llm)


def _tp_text(title_page, key: str) -> str:
    if title_page is None:
        return ""
    v = (title_page.get(key).value or "").strip()
    if not v or v.startswith("[") and "completed" in v.lower():
        return ""
    return v


def _sponsor_affiliation(title_page) -> str:
    sponsor = _tp_text(title_page, "sponsors")
    if not sponsor:
        return ""
    if sponsor.lower().startswith("name and legal"):
        return ""
    return sponsor


def _section6_personnel_from_title_page(title_page) -> dict[str, str]:
    """Title-page / cover fields only (no protocol scan)."""
    out: dict[str, str] = {}
    sponsor = _sponsor_affiliation(title_page)
    signatory = _tp_text(title_page, "sponsor_signatory")
    medical = _tp_text(title_page, "medical_officer")
    pi = _tp_text(title_page, "investigators")

    if sponsor:
        out[csr_export.personnel_key("Sponsor", 1)] = sponsor
    if signatory:
        out[csr_export.personnel_key("Sponsor", 2)] = signatory
    if medical:
        out[csr_export.personnel_key("Medical Adviser", 1)] = medical
    if pi:
        out[csr_export.personnel_key("Principal Investigator", 1)] = pi
    return out


def merge_section6_personnel(
    title_page,
    result=None,
    *,
    use_llm: bool = True,
) -> dict[str, str]:
    """Table II keys from title page + protocol administrative structure (same merge as CSR Composer)."""
    _tp = _section6_personnel_from_title_page(title_page)
    _proto: dict[str, str] = {}
    if result is not None:
        if use_llm:
            try:
                _proto = extract_section6_personnel_from_protocol(result)
            except Exception:
                _proto = {}
        if not _proto:
            _proto = extract_section6_personnel_regex(result)
    _merged = dict(_proto)
    for _k, _v in (_tp or {}).items():
        _v = (_v or "").strip()
        if not _v:
            continue
        _cur = (_merged.get(_k) or "").strip()
        if len(_v) >= len(_cur):
            _merged[_k] = _v
    return _merged


def extract_section6_personnel(title_page, result=None) -> dict[str, str]:
    """personnel_key -> 'Name and affiliation' string for Table II."""
    use_llm = os.environ.get("CSR_SEC6_PERSONNEL_LLM", "1").strip().lower() in (
        "1", "true", "yes", "on")
    return merge_section6_personnel(title_page, result, use_llm=use_llm)


_ADMIN_KW = re.compile(
    r"administrative\s+structure|study\s+organi[sz]ation|trial\s+organi[sz]ation|"
    r"principal\s+investigator|coordinating\s+investigator|sponsor|data\s+management|"
    r"statistic|biometr|randomi[sz]ation|monitor|steering\s+committee|data\s+safety|"
    r"safety\s+monitoring\s+board|\bdsmb\b|event\s+adjudication|central\s+laborator|"
    r"contract\s+research|clinical\s+research\s+associate|project\s+(manager|leader)|"
    r"study\s+cent(re|er)|trial\s+cent(re|er)|responsible\s+(person|officer)", re.I)


def extract_section6_protocol_title_page(result) -> dict[str, str]:
    """Protocol cover / synopsis header (first ~45 pp): sponsor, multicentre PI label, etc."""
    out: dict[str, str] = {}
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return out
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        head = "\n".join((doc[i].get_text("text") or "") for i in range(min(45, doc.page_count)))
        doc.close()
    except Exception:
        return out
    inv_m = re.search(r"Investigators:\s*\n\s*([^\n]+)", head, re.I)
    if inv_m:
        inv = inv_m.group(1).strip()
        if inv and not re.match(r"^multi\s*cent", inv, re.I):
            out[csr_export.personnel_key("Principal Investigator", 1)] = inv[:240]
    sp_m = re.search(r"Name of Sponsor/Company:\s*\n?\s*([^\n]+)", head, re.I)
    if sp_m:
        sp = re.sub(r"\s+", " ", sp_m.group(1).strip())
        if len(sp) > 3:
            out[csr_export.personnel_key("Sponsor", 1)] = sp[:240]
    return out


def _protocol_personnel_supplement(result, max_pages: int = 200) -> str:
    """Sentence-level personnel snippets (data management / monitoring) from the protocol body."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    _sents = (
        r"Data management will be coordinated by [^.]+\.",
        r"(?:Clinical )?[Mm]onitoring (?:will be |is )(?:performed |conducted )?by [^.]+\.",
        r"Statistical (?:analysis|reporting) (?:will be |is )(?:performed |conducted )?by [^.]+\.",
    )
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        lines: list[str] = []
        for i in range(min(max_pages, doc.page_count)):
            t = doc[i].get_text("text") or ""
            for pat in _sents:
                for m in re.finditer(pat, t, re.I | re.S):
                    lines.append(re.sub(r"\s+", " ", m.group(0)).strip())
        doc.close()
    except Exception:
        return ""
    return "\n".join(dict.fromkeys(lines))


def _protocol_admin_text(result, max_pages: int = 120, max_chars: int = 40000) -> str:
    """Protocol/SAP text where the administrative structure / personnel sit. Rather than the first
    N pages (which for a combined/appended PDF can be a publication supplement, not the admin
    section), KEEP the pages that actually mention administrative-structure terms, in reading order,
    so the real sponsor/investigators/committees/data-management/statistician content reaches the
    model. Falls back to the leading pages if no admin page is found. Read via fitz from the bytes."""
    raw = getattr(result, "pdf_bytes", None)
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        pages = [doc[i].get_text("text") or "" for i in range(min(max_pages, doc.page_count))]
        doc.close()
    except Exception:
        return ""
    hits = [p for p in pages if len(_ADMIN_KW.findall(p)) >= 2]
    text = "\n".join(hits) if hits else "\n".join(pages[:20])
    return _strip_toc_lines(text)[:max_chars]


_TOC_LEADER = re.compile(r"\.{4,}\s*\d+\s*$")        # "Heading .......... 44"
_TOC_NUMONLY = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+.+?\s+\d{1,3}\s*$")  # "8.4.1 Prev therapy 23"


def _strip_toc_lines(text: str) -> str:
    """Drop table-of-contents furniture (dot-leader lines and 'heading ... pageno' entries) so the
    dense administrative content reaches the model instead of being crowded out by the TOC."""
    out = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if _TOC_LEADER.search(s) or _TOC_NUMONLY.match(s):
            continue
        out.append(ln)
    return "\n".join(out)


_PERSONNEL_SYS = (
    "You extract the study administrative structure / principal study personnel from a clinical "
    "trial protocol, for CSR Section 6 (Table II). Return ONLY JSON. Copy names, academic degrees "
    "and affiliations EXACTLY as written in the protocol; never invent a person or organisation. "
    "Do NOT include addresses, telephone, fax or e-mail. If a role is not named, return null."
)


def _personnel_prompt(text: str) -> str:
    return (
        "From the protocol text below (title page, signature/approval page, administrative structure, "
        "sponsor / financing, coordinating centre, statistics, randomisation, data management, "
        "monitoring, central laboratories and committees), extract the named person or organisation "
        "for each role. Give 'Name, degree - Department, Institution, City, Country' exactly as "
        "written (omit any part not stated). Return JSON with these keys (value = string or null), "
        "nothing else:\n"
        '{"principal_investigator": null, "representative_pi": null, "coordinating_investigator": null, '
        '"sponsor": null, "sponsor_contact": null, '
        '"project_manager": null, "project_leader": null, "cra_monitor": null, '
        '"medical_adviser": null, "statistician": null, "laboratory": null, "data_management": null}\n\n'
        'Notes: "representative_pi" = a named deputy/representative of the Principal Investigator '
        '(e.g. "Representative of Principal Investigator", co-/deputy PI). "coordinating_investigator" '
        '= the coordinating investigator or coordinating research centre if named. "statistician" = '
        'the named biometry/statistics person or institute. Use null for any role not named in the '
        "text; never invent a name.\n\n"
        "PROTOCOL TEXT:\n" + (text or "")[:20000]
    )


_PERS_BAD = re.compile(
    r"^\s*(null|none|n/?a|not\s+(stated|applicable|available|specified|named)|\[.*\]|-+)\s*$", re.I)
_PERS_VALUE_SKIP = re.compile(
    r"^(?:sponsor\s+contact|sponsor\s+representative(?:\(s\))?|date|protocol\s+version"
    r"|original\s+protocol|investigators?)\s*:?\s*$",
    re.I,
)
_PERS_MAP = [
    ("principal_investigator", "Principal Investigator", 1),
    # The template repeats the 'Principal Investigator' row; the protocol's named deputy /
    # coordinating investigator fills the second occurrence instead of showing "Not available".
    ("coordinating_investigator", "Principal Investigator", 2),
    ("representative_pi", "Principal Investigator", 2),
    ("sponsor", "Sponsor", 1),
    ("sponsor_contact", "Sponsor", 2),
    ("project_manager", "Project Managers", 1),
    ("project_leader", "Project Leaders", 1),
    ("cra_monitor", "Clinical Research Associate(s)", 1),
    ("medical_adviser", "Medical Adviser", 1),
    ("statistician", "Statistician", 1),
    ("laboratory", "Laboratory investigator", 1),
    ("data_management", "Data Management", 1),
]


_PERS_LINE = re.compile(
    r"^(Principal Investigator|Coordinating Investigator|Statistician|Data [Mm]anagement|"
    r"Monitor|Sponsor(?:'s)?(?: Authorized)?(?: Medical)?(?: Officer)?|Medical [Mm]onitor|"
    r"Project [Mm]anager|Clinical [Mm]onitor)\s*[:.\-]\s*(.+)$",
    re.I | re.M,
)


def extract_section6_personnel_regex(result) -> dict[str, str]:
    """Deterministic Table II fill from protocol admin text (no LLM)."""
    out: dict[str, str] = {}
    out.update(extract_section6_protocol_title_page(result))
    text = _protocol_admin_text(result)
    text = "\n".join(filter(None, [text, _protocol_personnel_supplement(result)]))
    if not text.strip() and not out:
        return out
    label_map = {
        "principal investigator": ("Principal Investigator", 1),
        "coordinating investigator": ("Principal Investigator", 2),
        "representative": ("Principal Investigator", 2),
        "statistician": ("Statistician", 1),
        "data management": ("Data Management", 1),
        "monitor": ("Clinical Research Associate(s)", 1),
        "clinical monitor": ("Clinical Research Associate(s)", 1),
        "clinical research associate": ("Clinical Research Associate(s)", 1),
        "project manager": ("Project Managers", 1),
        "project leader": ("Project Leaders", 1),
        "sponsor": ("Sponsor", 1),
        "sponsor's authorized": ("Sponsor", 2),
        "medical monitor": ("Medical Adviser", 1),
        "medical adviser": ("Medical Adviser", 1),
        "laboratory": ("Laboratory investigator", 1),
    }
    for m in _PERS_LINE.finditer(text):
        role_raw = m.group(1).strip()
        val = re.sub(r"\s+", " ", m.group(2).strip())
        if len(val) < 4 or _PERS_BAD.match(val) or _PERS_VALUE_SKIP.match(val):
            continue
        key_low = role_raw.lower()
        mapped = None
        for frag, tpl in label_map.items():
            if frag in key_low:
                mapped = tpl
                break
        if not mapped:
            continue
        if mapped[0] == "Sponsor" and re.match(r"^sponsor\s+", val, re.I):
            continue
        out[csr_export.personnel_key(mapped[0], mapped[1])] = val[:240]
    for blob in (text,):
        dm = re.search(r"Data management will be coordinated by ([^.]+)\.", blob, re.I)
        if dm:
            out[csr_export.personnel_key("Data Management", 1)] = re.sub(
                r"\s+", " ", dm.group(1).strip())[:240]
        cra = re.search(
            r"(?:Clinical monitoring|Monitoring) (?:will be |is )(?:performed |conducted )?by ([^.]+)\.",
            blob,
            re.I,
        )
        if cra:
            out.setdefault(
                csr_export.personnel_key("Clinical Research Associate(s)", 1),
                re.sub(r"\s+", " ", cra.group(1).strip())[:240],
            )
    return out


def extract_section6_personnel_from_protocol(result) -> dict[str, str]:
    """LLM extraction of the protocol's administrative-structure personnel -> personnel_key -> value,
    mapped to the template Table II rows. Fabrication-guarded; roles not named are omitted."""
    out: dict[str, str] = {}
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return out
    try:
        gw = gateway()
        if not gw.available:
            return out
    except Exception:
        return out
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return out
    text = _protocol_admin_text(result)
    if not text.strip():
        return out
    try:
        resp = pip_bridge.run_sync(orig(
            gw, system=_PERSONNEL_SYS, prompt=_personnel_prompt(text),
            images=None, max_tokens=1200))
    except Exception:
        return out
    data = resp.data if (resp and isinstance(getattr(resp, "data", None), dict)) else {}
    for jk, label, occ in _PERS_MAP:
        v = data.get(jk)
        if isinstance(v, str):
            v = v.strip()
            if v and not _PERS_BAD.match(v):
                out[csr_export.personnel_key(label, occ)] = v
    return out


def merge_section5_subs(existing: list[dict] | None, extracted: list[dict]) -> list[dict]:
    """Fill empty bodies on seeded titles; leave non-empty (manual) content untouched."""
    if existing is None:
        return extracted
    by_title = {(n.get("title") or "").strip().lower(): n for n in extracted}
    for node in existing:
        t = (node.get("title") or "").strip().lower()
        ex = by_title.get(t)
        if not ex:
            continue
        if not (node.get("body") or "").strip() and (ex.get("body") or "").strip():
            node["body"] = ex["body"]
            node["source"] = ex.get("source") or "protocol"
    if extracted and existing:
        ec = (extracted[0].get("ethics_committee_table") or "").strip()
        if ec:
            existing[0]["ethics_committee_table"] = ec
    return existing


def populate_sec56_session(
    session_state: dict[str, Any],
    result,
    title_page,
    *,
    doc_id: str = "",
) -> None:
    """Called from _build_protocol: extract when possible, never overwrite manual edits."""
    extracted5 = extract_section5_subs_with_title_page(result, title_page)
    merged = merge_section5_subs(session_state.get("csr_sec5_subs"), extracted5)
    try:
        import csr_section_integrity as _si
        merged = _si.repair_sec5_subs(merged)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_sections_56")
    session_state["csr_sec5_subs"] = merged
    for bkey in list(session_state.keys()):
        if not bkey.startswith("csr_sec5_subs_") or not bkey.endswith("_b"):
            continue
        if not (session_state.get(bkey) or "").strip():
            sid = bkey[len("csr_sec5_subs_") : -2]
            for node in _walk_subs(session_state["csr_sec5_subs"]):
                if node.get("id") == sid and (node.get("body") or "").strip():
                    session_state[bkey] = node["body"]
                    break

    # Personnel for §6 Table II: the protocol's administrative-structure section (LLM) fills the
    # roles the title page does not carry. Where BOTH carry the same role, keep the MORE COMPLETE
    # value (e.g. the protocol's "Name - Department, Institution, City" over the title page's bare
    # name) so a role is never shown name-only when the full affiliation is available.
    _merged_pers = merge_section6_personnel(title_page, result, use_llm=True)
    for key, val in _merged_pers.items():
        if not (val or "").strip():
            continue
        cur = (session_state.get(f"csr_pers_{key}") or "").strip()
        if cur:
            continue
        session_state[f"csr_pers_{key}"] = val
        session_state[f"csr_pers_{key}_in"] = val

    if doc_id:
        session_state[f"csr_sec56_seeded_{doc_id}"] = True


def _walk_subs(nodes: list[dict]):
    for n in nodes or []:
        yield n
        yield from _walk_subs(n.get("children") or [])


def section5_markdown_for_export(nodes: list[dict] | None, prefix: str = "5") -> str:
    """Render §5 sub-tree for audit exports."""
    if not nodes:
        return "_[No §5 content — fill Ethics sub-sections in the CSR Composer]_"

    lines: list[str] = []

    def _walk(sub: list[dict], pfx: str) -> None:
        for i, node in enumerate(sub):
            num = f"{pfx}.{i + 1}"
            title = (node.get("title") or "").strip() or "(untitled)"
            body = (node.get("body") or "").strip()
            lines.append(f"### {num} {title}")
            lines.append("")
            lines.append(body or "_[empty — manual entry]_")
            lines.append("")
            _walk(node.get("children") or [], num)

    _walk(nodes, prefix)
    return "\n".join(lines).strip()


def section6_personnel_markdown(personnel: dict[str, str]) -> str:
    if not personnel:
        return "_[No personnel pre-filled — complete Table II in the CSR Composer]_"
    lines = ["| Role | Name and affiliation |", "| --- | --- |"]
    for key in sorted(personnel.keys()):
        val = (personnel.get(key) or "").strip()
        lines.append(f"| {key} | {val or '_[empty]_'} |")
    return "\n".join(lines)
