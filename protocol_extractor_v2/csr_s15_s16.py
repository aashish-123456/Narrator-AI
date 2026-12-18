"""CSR Section 15 (References) and Section 16 (Appendices) -- evidence-driven generation.

Implements the Dec-17 master prompt for §15/§16:

  * §15 lists ONLY references that are actually CITED in the finished CSR text, resolved against the
    reference lists that exist in the supplied source documents (Protocol, SAP, publication
    supplement ...). Entries are reproduced verbatim from the source, de-duplicated, numbered. Cited
    works with no source entry and source entries that are never cited are REPORTED, never invented
    or silently added.
  * §16 keeps the CSR TEMPLATE's own appendix headings (the template is the structural authority)
    and adds, under each, a status line -- PROVIDED / PROVIDED (PARTIAL) / CROSS-REFERENCE /
    NOT PROVIDED -- with the supporting source evidence (document, version, date, source pages).
    Nothing is fabricated; summary TLF tables stay in Section 14.
  * A traceability matrix + validation report (spec outputs C and D) is written next to the DOCX
    as <stem>_S15_S16_traceability.md / .json for the medical writer (NOT inserted in the CSR).

Runs as a POST-SAVE python-docx pass (no Word COM), after the CSR body is complete, so the
citation scan sees the real report text. Study-agnostic: documents, identities, reference lists,
citations and appendix evidence are all discovered from the inputs.
"""
from __future__ import annotations

import copy
import json
import os
import re
import unicodedata

NOT_APPLICABLE = "Not Applicable"     # the CSR's bare data-gap marker (user rule)

# --------------------------------------------------------------------------------------------- utils

_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
           "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
_DATE = r"\d{1,2}\s+(?:" + _MONTHS + r")[a-z]*\.?\s+\d{4}"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _page_texts(results) -> list:
    """[(doc_index, page_no_1based, text)] for every page of every supplied source PDF."""
    out = []
    try:
        import fitz
    except Exception:
        return out
    for di, r in enumerate(results or []):
        pdf = getattr(r, "pdf_bytes", None)
        if not pdf:
            continue
        try:
            with fitz.open(stream=pdf, filetype="pdf") as d:
                for p in range(d.page_count):
                    out.append((di, p + 1, d[p].get_text()))
        except Exception:
            continue
    return out


def _fname(results, di) -> str:
    try:
        r = results[di]
        return (getattr(r, "filename", "") or getattr(r, "source_document", "") or f"input document {di + 1}")
    except Exception:
        return f"input document {di + 1}"


# ------------------------------------------------------------------ 1. source document segmentation
_HDR_SAP = re.compile(r"Statistical\s+Analysis\s+Plan", re.I)
_HDR_PROTO = re.compile(r"(?:Clinical\s+Study\s+)?Protocol(?:\s+Amendment\s+[\d.]+)?\s*:?\s*[A-Z]{2,}[A-Z0-9]*-[A-Z0-9-]+", re.I)
_HDR_PUB = re.compile(r"Supplementary\s+(?:appendix|material)|Supplement\s+to\s*:", re.I)


def segment_documents(pages) -> list:
    """Split the supplied PDF page stream into logical source documents (a combined upload can hold a
    publication supplement + Protocol + SAP). A page is typed by its running header (first ~400
    chars); untyped pages inherit the previous page's type. Returns contiguous segments."""
    segs, cur = [], None
    for di, pno, text in pages:
        head = text[:400]
        if _HDR_SAP.search(head):
            t = "sap"
        elif _HDR_PUB.search(head):
            t = "publication"
        elif _HDR_PROTO.search(head):
            t = "protocol"
        else:
            t = cur["type"] if (cur and cur["doc"] == di) else "unknown"
        if cur is None or cur["type"] != t or cur["doc"] != di:
            cur = {"type": t, "doc": di, "first": pno, "last": pno, "texts": []}
            segs.append(cur)
        cur["last"] = pno
        cur["texts"].append((pno, text))
    return segs


def _seg_text(seg) -> str:
    return "\n".join(t for _p, t in seg["texts"])


def identify(seg) -> dict:
    """Document identity from the segment's own text (never assumed)."""
    txt = _seg_text(seg)
    flat = _ws(txt)
    ident = {"type": seg["type"], "pages": f"{seg['first']}–{seg['last']}"}
    if seg["type"] == "protocol":
        m = re.search(r"Protocol\s+Amendment\s+([\d.]+)\s*:\s*([A-Z0-9][A-Z0-9-]{4,})\s+(" + _DATE + ")", flat, re.I)
        if m:
            ident.update(version=f"Amendment {m.group(1)}", number=m.group(2), date=m.group(3))
        hist = {}
        for v, dt in re.findall(r"Amendment\s+(\d+\.\d+)\s*\((?:dated\s+)?(" + _DATE + r")\)", flat, re.I):
            hist.setdefault(v, dt)
        if m:
            hist.setdefault(m.group(1), m.group(3))
        def _when(kv):
            # chronological order (Amendment 1.2 is dated AFTER 2.0 in RAPIDe-3), version as tie-break
            import datetime as _dt
            for fmt in ("%d %B %Y", "%d %b %Y"):
                try:
                    return (_dt.datetime.strptime(kv[1].replace(".", ""), fmt), [int(x) for x in kv[0].split(".")])
                except Exception:
                    continue
            return (_dt.datetime.max, [int(x) for x in kv[0].split(".")])
        ident["amendments"] = sorted(hist.items(), key=_when)
    elif seg["type"] == "sap":
        m = re.search(r"SAP\s+Version\s+([\d.]+)\s*,?\s*(" + _DATE + ")", flat, re.I)
        if m:
            ident.update(version=f"Version {m.group(1)}", date=m.group(2))
        n = re.search(r"Statistical\s+Analysis\s+Plan\s+for\s+([A-Z0-9][A-Z0-9-]{4,})", flat, re.I)
        if n:
            ident["number"] = n.group(1)
    elif seg["type"] == "publication":
        m = re.search(r"Supplement\s+to\s*:\s*(.+?https?://doi\.org/\S+?)(?:\.\s|\s|$)", flat, re.I)
        if not m:
            m = re.search(r"Supplement\s+to\s*:\s*(.{30,400}?\.\s+[A-Z][A-Za-z ]+\s+\d{4}[^.]*\.)", flat)
        if m:
            ident["citation"] = _ws(m.group(1)).rstrip(".") + "."
    return ident


def _internal_appendices(seg) -> list:
    """The document's OWN appendices ('APPENDIX 1: ...', 'APPENDIX A: ...') -- listed as sub-items of
    the CSR appendix that holds the document, never as CSR appendices themselves."""
    try:
        import csr_assembly as ca
    except Exception:
        return []
    best = {}
    for _p, text in seg["texts"]:
        lines = text.splitlines()
        for li, ln in enumerate(lines):
            m = ca._APPX_HDR_RE.match(ln.strip())
            if not m:
                continue
            key = m.group(1).upper()
            raw_title = m.group(2)
            # a title wrapped onto the next line continues in lower case ("... and Gehan score" /
            # "transformation") -- join it so the title is complete
            nxt = lines[li + 1].strip() if li + 1 < len(lines) else ""
            if (nxt and nxt[:1].islower() and len(nxt) < 60 and not re.search(r"[.:;]\s*$", raw_title.strip())
                    and not re.search(r"\.{3,}", raw_title)):
                raw_title = raw_title.rstrip() + " " + nxt
            title = ca._appx_clean_title(raw_title)
            if len(title) < 4:
                continue
            score = (0 if title.isupper() else 1, len(title))
            if key not in best or score > best[key][0]:
                best[key] = (score, title)
    order = sorted(best, key=lambda k: (0, int(k)) if k.isdigit() else (1, k))
    return [f"Appendix {k}: {ca._appx_titlecase(best[k][1])}" for k in order]


def _find_section_pages(seg, rx) -> list:
    """Body pages (not a contents page) of a segment whose text matches `rx`."""
    hits = []
    for pno, text in seg["texts"]:
        if re.search(r"(?im)^\s*contents\s*$", text) or re.search(r"\.{6,}", text):
            continue
        if re.search(rx, text, re.I):
            hits.append(pno)
    return hits


# ----------------------------------------------------------------------- 2. reference list discovery
_REF_HEAD = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:LIST\s+OF\s+REFERENCES|REFERENCES|BIBLIOGRAPHY|"
                       r"Supplementary\s+references|Literature\s+cited)\s*$", re.I)
_REF_STOP = re.compile(r"^\s*(?:\d+\.?\s+[A-Z][A-Z0-9 ,/&()\-]{3,}|APPENDI(?:X|CES)\b.*)\s*$")
_RUNNING = re.compile(r"(?i)^(?:page\s+\d+(?:\s+of\s+\d+)?|confidential(?:\s+page.*)?|"
                      r".*pharvaris.*|deucrictibant|pha-?\d+.*|.*protocol\s+amendment.*|"
                      r".*statistical\s+analysis\s+plan\s+for.*|sap\s+version.*|" + _DATE + r")$")


def _reference_blocks(seg) -> list:
    """[(page_of_heading, raw_text)] of each reference list in the segment (TOC lines skipped)."""
    blocks = []
    pages = seg["texts"]
    for idx, (pno, text) in enumerate(pages):
        if re.search(r"(?im)^\s*(?:table\s+of\s+)?contents\s*$", text):
            continue                                   # a contents page lists the heading, not the list
        lines = text.splitlines()
        for li, ln in enumerate(lines):
            if not _REF_HEAD.match(ln) or re.search(r"\.{4,}", ln):
                continue
            body, stop = [], False
            for pj in range(idx, min(idx + 5, len(pages))):
                src = pages[pj][1].splitlines()
                start = li + 1 if pj == idx else 0
                for l2 in src[start:]:
                    s = l2.strip()
                    if not s or _RUNNING.match(s):
                        continue
                    if _REF_STOP.match(s) and not _REF_HEAD.match(s):
                        stop = True
                        break
                    body.append(s)
                if stop:
                    break
            if body:
                blocks.append((pno, "\n".join(body)))
            break
    return blocks


_PERSON_START = re.compile(r"^[A-Z][\w'’\-]+(?:[\s-][A-Z][\w'’\-]+)?(?:,?\s+[A-Z]{1,3}(?:[,.]|\s+[A-Z])|,\s+[A-Z][a-z\w]+,)")
_ORG_START = re.compile(r"^(?:[A-Z]{2,}[\w-]*\.?\s|ICH\s+E\d|[A-Z][a-z]+(?:\s[A-Z][a-z]+){0,3}\.\s+[A-Z]|"
                        r"[A-Z][\w\-]*[®™])")     # trade-name entry, e.g. "Firazyr® (icatibant) prescribing ..."
# a bare chapter number that bleeds onto the last entry ("... AB375. 19." from "19. APPENDICES")
_TRAILING_CHAPTER = re.compile(r"\s+\d{1,2}\.?\s*$")


def _split_entries(raw: str) -> list:
    lines = [l.strip() for l in raw.splitlines() if l.strip()]
    # a reference number printed on its own line ("1" / "[1]") belongs to the next line
    merged = []
    for l in lines:
        if merged and re.fullmatch(r"\[?\(?\d{1,3}[.)\]]?", merged[-1]):
            merged[-1] = merged[-1] + " " + l
        else:
            merged.append(l)
    lines = merged
    numbered = sum(1 for l in lines if re.match(r"^\[?\(?\d{1,3}[.)\]]?\s+[A-Z]", l))
    if numbered >= 2:
        out, cur = [], ""
        for l in lines:
            if re.match(r"^\[?\(?\d{1,3}[.)\]]?\s+[A-Z]", l):
                if cur:
                    out.append(cur)
                cur = re.sub(r"^\[?\(?\d{1,3}[.)\]]?\s+", "", l)
            else:
                cur += " " + l
        if cur:
            out.append(cur)
        return [_TRAILING_CHAPTER.sub("", _ws(x)) for x in out if len(_ws(x)) > 15]
    # UNNUMBERED: a new reference starts on a new line with an author (Surname Initials,) or an
    # organisation, after the previous reference is complete (ends with '.' / ')' / a URL).
    out, cur = [], ""
    for l in lines:
        complete = bool(cur) and (re.search(r"[.)]\s*$", cur) or re.search(r"https?://\S+$|accessed", cur, re.I))
        has_year = bool(re.search(r"\b(?:19|20)\d{2}\b", cur))
        if cur and complete and (_PERSON_START.match(l) or (_ORG_START.match(l) and has_year)):
            out.append(cur)
            cur = l
        else:
            cur = (cur + " " + l).strip()
    if cur:
        out.append(cur)
    out = [_TRAILING_CHAPTER.sub("", _ws(x)) for x in out if len(_ws(x)) > 15]
    if len(out) <= 1:
        try:
            import csr_assembly as ca
            flat = ca._REF_TRAILER_RE.sub("", _ws(raw))
            return [_ws(x) for x in ca._split_unnumbered_refs(flat)]
        except Exception:
            pass
    return out


def _first_author(entry: str) -> str:
    m = re.match(r"^\s*([A-Z][\w'’\-]*(?:\s+[A-Z][\w'’\-]*)?)", unicodedata.normalize("NFC", entry))
    return m.group(1) if m else entry.split(" ")[0]


def _years(entry: str) -> list:
    return re.findall(r"\b(19\d{2}|20\d{2})\b", entry)


def _year(entry: str) -> str:
    """Publication year: prefer the journal-citation year ('2021;9(1)', '2020 Nov;', '(1998)'),
    not a year inside the title ('... 2020 guidelines ...')."""
    m = re.search(r"\b(19\d{2}|20\d{2})(?=\s*[;:]|\s+(?:" + _MONTHS + r")\b|\))", entry, re.I)
    if m:
        return m.group(1)
    ys = _years(entry)
    return ys[-1] if ys else ""


def collect_reference_entries(segs) -> list:
    entries = []
    for seg in segs:
        for pno, raw in _reference_blocks(seg):
            for e in _split_entries(raw):
                fa = _first_author(e)
                doi = re.search(r"\b10\.\d{4,9}/\S+", e)
                entries.append({
                    "text": e, "first_author": fa, "key": _norm(fa.split()[0]) if fa else "",
                    "year": _year(e), "years": _years(e), "doi": doi.group(0).rstrip(".") if doi else "",
                    "source_type": seg["type"], "doc": seg["doc"], "page": pno,
                    "incomplete": (not _year(e)) or len(e) < 40,
                })
    return entries


# ------------------------------------------------------------------------------ 3. citation scanning
_PAREN = re.compile(r"\(([^()]{2,200})\)")
_NOT_AUTHOR = re.compile(r"(?i)\b(?:dated|amendment|version|section|table|figure|appendix|visit|day|week|"
                         + _MONTHS + r")\b")


def scan_citations(paragraph_texts) -> list:
    """Author-year citations in the CSR body: '(Busse 2021, Maurer 2022)', '(Feingold, 1996)',
    '(VAS-3; Lumry 2011, Kusuma 2012)', '(FDA Report of Public Meeting 2018)'. Dates, amendment
    versions and cross-references are ignored. Returns [{'name','key','year','text'}] (de-duplicated)."""
    cites, seen = [], set()
    for t in paragraph_texts:
        for m in _PAREN.finditer(t or ""):
            grp = m.group(1)
            if not re.search(r"\b(?:19|20)\d{2}\b", grp):
                continue
            parts = []
            for piece in re.split(r";", grp):
                for sub in re.split(r",(?!\s*(?:19|20)\d{2}\b)", piece):
                    parts.append(sub.strip())
            for part in parts:
                mm = re.match(r"^(.*?)[,\s]+((?:19|20)\d{2})[a-z]?$", part.strip())
                if not mm:
                    continue
                name = mm.group(1).strip().strip(",")
                if not name or not re.match(r"^[A-Z]", name) or _NOT_AUTHOR.search(name) or re.search(r"\d{1,2}\s*$", name):
                    continue
                name = re.sub(r"\s+et\s+al\.?$", "", name)
                key = (_norm(name.split()[0]), mm.group(2))
                if key in seen:
                    continue
                seen.add(key)
                cites.append({"name": name, "key": key[0], "year": key[1], "text": f"({grp})"})
    return cites


def scan_guideline_mentions(paragraph_texts) -> set:
    found = set()
    for t in paragraph_texts:
        for m in re.finditer(r"\bICH\s+(E\d+)\s*(?:\((R\d)\))?", t or ""):
            found.add(f"ICH {m.group(1)}" + (f"({m.group(2)})" if m.group(2) else ""))
    return found


_SRC_PRIORITY = {"protocol": 0, "sap": 1, "publication": 2}


def resolve_references(entries, cites, guidelines) -> dict:
    """Match citations to source reference entries (first-author surname + year; ICH guidelines by
    identifier). Returns cited entries (deduped, alphabetical), unmatched citations, uncited entries."""
    cited, used, unmatched = [], set(), []
    for c in cites:
        hits = [i for i, e in enumerate(entries) if e["key"] and e["key"] == c["key"] and e["year"] == c["year"]]
        if not hits:
            same = [i for i, e in enumerate(entries) if e["key"] and e["key"] == c["key"]]
            if same and len({_norm(entries[i]["text"])[:40] for i in same}) == 1 and c["year"] in entries[same[0]].get("years", []):
                hits = same
        if not hits:
            unmatched.append(c)
            continue
        # one entry per citation: prefer the Protocol's / SAP's own list (the CSR text is lifted from
        # them) over the publication supplement, then the earliest occurrence
        used.add(min(hits, key=lambda i: (_SRC_PRIORITY.get(entries[i]["source_type"], 9), i)))
    for g in guidelines:
        gid = _norm(g)
        for i, e in enumerate(entries):
            head = _norm(e["text"][:20])
            if head.startswith(gid) and (("r1" in gid) == ("r1" in head[:len(gid) + 2])):
                used.add(i)
    out, seen = [], set()
    for i in sorted(used, key=lambda i: (_norm(entries[i]["text"][:40]), entries[i]["year"])):
        sig = (_norm(entries[i]["text"])[:60])
        if sig in seen:
            continue
        seen.add(sig)
        out.append(entries[i])
    uncited = [e for i, e in enumerate(entries) if i not in used]
    return {"cited": out, "unmatched": unmatched, "uncited": uncited}


# ------------------------------------------------------------------------ 4. §16 appendix evidence
_APPX_KEYS = [
    ("signatures", r"signature"),
    ("pub_based", r"publications?\s+based\s+on"),
    ("pub_referenced", r"publications?\s+referenced|important\s+publications"),
    ("crf_sae", r"crfs?\s+for\s+deaths"),
    ("crf_other", r"other\s+crfs"),
    ("crfs", r"^case\s+report\s+forms$"),
    ("crf_sample", r"case\s+report\s+form"),
    ("protocol", r"protocol"),
    ("ethics", r"ethic|\biec\b|\birb\b|subject\s+information|consent"),
    ("regulatory", r"regulatory\s+approval"),
    ("investigators", r"investigators?|study\s+personnel|important\s+participants"),
    ("randomisation", r"randomi[sz]ation"),
    ("batches", r"study\s+drugs?|batch"),
    ("audit", r"audit"),
    ("sap", r"statistical"),
    ("labqa", r"laborator"),
    ("listings", r"patient\s+data\s+listings|data\s+listings"),
    ("study_info", r"study\s+information"),
]


def _appx_key(title: str) -> str:
    t = re.sub(r"^\s*16(?:\.\d+)*\.?\s*", "", title or "").strip()
    for k, rx in _APPX_KEYS:
        if re.search(rx, t, re.I):
            return k
    return ""


def appendix_evidence(segs, results, ref_result, tlf_labels=()) -> dict:
    """{key: (STATUS, text, source)} built only from what the supplied documents contain."""
    ev = {}
    proto = next((s for s in segs if s["type"] == "protocol"), None)
    sap = next((s for s in segs if s["type"] == "sap"), None)
    pub = next((s for s in segs if s["type"] == "publication"), None)

    if proto:
        pid = identify(proto)
        name = f"Clinical Study Protocol {pid.get('number', '')}".strip()
        ver = ", ".join(x for x in (pid.get("version"), pid.get("date")) if x)
        hist = "; ".join(f"{v} ({d})" for v, d in pid.get("amendments", []))
        sub = _internal_appendices(proto)
        txt = f"{name}{', ' + ver if ver else ''}."
        if hist:
            txt += f" Amendment history: {hist}."
        if sub:
            txt += " Protocol appendices: " + "; ".join(sub) + "."
        ev["protocol"] = ("PROVIDED", txt, f"{_fname(results, proto['doc'])}, pages {pid['pages']}")
    if sap:
        sid = identify(sap)
        name = f"Statistical Analysis Plan{' for ' + sid['number'] if sid.get('number') else ''}"
        ver = ", ".join(x for x in (sid.get("version"), sid.get("date")) if x)
        sub = _internal_appendices(sap)
        txt = f"{name}{', ' + ver if ver else ''}."
        if sub:
            txt += " SAP appendices: " + "; ".join(sub) + "."
        ev["sap"] = ("PROVIDED", txt, f"{_fname(results, sap['doc'])}, pages {sid['pages']}")
    if pub:
        bid = identify(pub)
        if bid.get("citation"):
            ev["pub_based"] = ("PROVIDED", f"Primary publication of this study: {bid['citation']} "
                               f"The publication's supplementary appendix was supplied.",
                               f"{_fname(results, pub['doc'])}, pages {bid['pages']}")
        inv = _find_section_pages(pub, r"investigators\s+and\s+study\s+sites|study\s+sites\s+and\s+investigators")
        if inv:
            ev["investigators"] = ("PROVIDED (PARTIAL)",
                                   "The list of investigators and study sites is given in the publication "
                                   "supplementary appendix; see also Section 6. Curricula vitae or equivalent "
                                   "summaries of training and experience were not supplied.",
                                   f"{_fname(results, pub['doc'])}, page(s) {', '.join(map(str, inv[:3]))}")
        eth = _find_section_pages(pub, r"(?:ethics\s+committee|institutional\s+review\s+board)[^\n]{0,60}approval")
        if eth:
            ev["ethics"] = ("PROVIDED (PARTIAL)",
                            "Ethics committee / institutional review board approval numbers by country are given "
                            "in the publication supplementary appendix; see also Section 5. Representative written "
                            "patient information and sample consent forms were not supplied.",
                            f"{_fname(results, pub['doc'])}, page(s) {', '.join(map(str, eth[:3]))}")
    n_ref = len(ref_result.get("cited", [])) if ref_result else 0
    ev["pub_referenced"] = ("CROSS-REFERENCE",
                            f"The {n_ref} publication(s) cited in this report are listed in Section 15. "
                            "Copies of the publications were not supplied with the source documents.", "Section 15")
    if not any(re.search(r"\blisting", l or "", re.I) for l in tlf_labels):
        ev["listings"] = ("NOT PROVIDED",
                          "No patient-level data listings were supplied. Summary tables (e.g. protocol deviations, "
                          "demographics, adverse events) are presented in the body of the report and Section 14.", "")
    std = {
        "crf_sample": "A sample case report form was not supplied with the source documents.",
        "regulatory": "Regulatory approval documentation was not supplied with the source documents.",
        "signatures": "Signed investigator / sponsor signature pages were not supplied; the report's signature "
                      "pages are to be completed by the signatories.",
        "randomisation": "The randomisation scheme and codes were not supplied with the source documents.",
        "batches": "Investigational product batch information was not supplied (required only when more than "
                   "one batch was used).",
        "audit": "Audit certificates were not supplied with the source documents.",
        "labqa": "Inter-laboratory standardisation / laboratory quality assurance documentation was not supplied.",
        "crfs": "Case report forms were not supplied with the source documents.",
        "crf_sae": "CRFs for deaths, other serious adverse events and withdrawals for adverse events were not supplied.",
        "crf_other": "No other case report forms were supplied.",
        "ethics": "Ethics committee / IRB documentation and consent forms were not supplied; see Section 5.",
        "investigators": "Investigator lists and curricula vitae were not supplied; see Section 6.",
        "protocol": "The clinical study protocol was not identified in the supplied documents.",
        "sap": "The statistical analysis plan was not identified in the supplied documents.",
        "pub_based": "No publication based on this study was identified in the supplied documents.",
    }
    for k, t in std.items():
        ev.setdefault(k, ("NOT PROVIDED", t, ""))
    return ev


# ------------------------------------------------------------------------ 5. DOCX rewrite (post-save)
def _style_id(p_el, qn) -> str:
    ps = p_el.find(qn("w:pPr") + "/" + qn("w:pStyle"))
    return (ps.get(qn("w:val")) or "").lower() if ps is not None else ""


def _ptext(el, qn) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()


def _is_h1(el, qn) -> bool:
    sid = _style_id(el, qn)
    return sid in ("heading1", "heading 1") or sid.endswith("heading1")


def _clone_para(template_el, text, qn, italic_prefix: str = ""):
    np_ = copy.deepcopy(template_el)
    for child in list(np_):
        if child.tag != qn("w:pPr"):
            np_.remove(child)
    tr = template_el.find(qn("w:r"))
    rpr = tr.find(qn("w:rPr")) if tr is not None else None
    from docx.oxml import OxmlElement

    def _run(s, italic=False):
        r = OxmlElement("w:r")
        if rpr is not None:
            r.append(copy.deepcopy(rpr))
        if italic:
            rp = r.find(qn("w:rPr"))
            if rp is None:
                rp = OxmlElement("w:rPr")
                r.insert(0, rp)
            if rp.find(qn("w:i")) is None:
                rp.append(OxmlElement("w:i"))
        t = OxmlElement("w:t")
        t.text = s
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        r.append(t)
        np_.append(r)

    if italic_prefix:
        _run(italic_prefix, italic=True)
    _run(text)
    return np_


def _set_indent(p_el, twips: int, qn):
    from docx.oxml import OxmlElement
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        ppr.append(ind)
    ind.set(qn("w:left"), str(twips))
    for a in ("w:hanging", "w:firstLine"):
        if ind.get(qn(a)) is not None:
            del ind.attrib[qn(a)]


def apply_s15_s16(docx_path: str, results, tlf_labels=()) -> dict:
    """Rewrite §15 from cited references and annotate §16 template headings with source-evidence
    status lines, then write the traceability/validation report. Best-effort; returns a summary."""
    from docx import Document
    from docx.oxml.ns import qn
    summary = {"s15": 0, "s16": 0, "report": ""}
    pages = _page_texts(results)
    if not pages:
        return summary
    segs = segment_documents(pages)
    entries = collect_reference_entries(segs)

    d = Document(docx_path)
    body = d.element.body
    kids = list(body)
    h15 = next((i for i, el in enumerate(kids) if el.tag == qn("w:p") and _is_h1(el, qn)
                and _ptext(el, qn).upper() == "REFERENCES"), None)
    h16 = next((i for i, el in enumerate(kids) if el.tag == qn("w:p") and _is_h1(el, qn)
                and _ptext(el, qn).upper() == "APPENDICES"), None)

    # body text for the citation scan: everything except §15/§16 and TOC entries
    texts = []
    for i, el in enumerate(kids):
        if el.tag != qn("w:p"):
            continue
        if h15 is not None and i >= h15:
            break
        if _style_id(el, qn).startswith("toc"):
            continue
        texts.append(_ptext(el, qn))
    cites = scan_citations(texts)
    guidelines = scan_guideline_mentions(texts)
    ref = resolve_references(entries, cites, guidelines)

    # ---- §15: replace body with the cited references; nothing cited -> "Not Applicable" ----
    if h15 is not None:
        end = next((i for i in range(h15 + 1, len(kids)) if kids[i].tag == qn("w:p") and _is_h1(kids[i], qn)
                    and _ptext(kids[i], qn)), len(kids))
        tmpl = next((kids[i] for i in range(h15 + 1, end) if kids[i].tag == qn("w:p") and _ptext(kids[i], qn)), None)
        if tmpl is not None:
            tmpl = copy.deepcopy(tmpl)
            for el in kids[h15 + 1:end]:
                if el.tag == qn("w:sectPr") or el.find(".//" + qn("w:sectPr")) is not None:
                    continue
                body.remove(el)
            anchor = kids[h15]
            lines15 = ([f"{n}. {e['text']}" for n, e in enumerate(ref["cited"], 1)]
                       or [NOT_APPLICABLE])                # user rule: unavailable -> "Not Applicable"
            for ln15 in lines15:
                np_ = _clone_para(tmpl, ln15, qn)
                anchor.addnext(np_)
                anchor = np_
            summary["s15"] = len(ref["cited"])
            kids = list(body)
            h16 = next((i for i, el in enumerate(kids) if el.tag == qn("w:p") and _is_h1(el, qn)
                        and _ptext(el, qn).upper() == "APPENDICES"), None)

    # ---- §16: status line under each template appendix heading ----
    ev = appendix_evidence(segs, results, ref, tlf_labels)
    rows16 = []
    if h16 is not None:
        end = next((i for i in range(h16 + 1, len(kids)) if kids[i].tag == qn("w:p") and _is_h1(kids[i], qn)
                    and _ptext(kids[i], qn)), len(kids))
        # remove status lines from a previous pass (idempotent)
        for el in kids[h16 + 1:end]:
            if el.tag == qn("w:p") and (re.match(r"^Status:\s", _ptext(el, qn))
                                        or _ptext(el, qn) == NOT_APPLICABLE):
                body.remove(el)
        kids = list(body)
        end = next((i for i in range(h16 + 1, len(kids)) if kids[i].tag == qn("w:p") and _is_h1(kids[i], qn)
                    and _ptext(kids[i], qn)), len(kids))
        lead = next((kids[i] for i in range(h16 + 1, end) if kids[i].tag == qn("w:p") and _ptext(kids[i], qn)), None)
        targets = []
        for i in range(h16 + 1, end):
            el = kids[i]
            if el.tag != qn("w:p"):
                continue
            t = _ptext(el, qn)
            if not t or el is lead:
                continue
            k = _appx_key(t)
            if k and k != "study_info" and k in ev:
                targets.append((el, t, k))
        for el, t, k in targets:
            status, text, src = ev[k]
            if status == "NOT PROVIDED":
                # user rule (Dec-17): an unavailable appendix shows the bare marker "Not Applicable";
                # the reason stays in the traceability report for the medical writer
                sp = _clone_para(lead if lead is not None else el, NOT_APPLICABLE, qn)
            else:
                line = f"{text}" + (f" Source: {src}." if src else "")
                sp = _clone_para(lead if lead is not None else el, line, qn, italic_prefix=f"Status: {status}. ")
            _set_indent(sp, 567, qn)
            el.addnext(sp)
            rows16.append({"appendix": re.sub(r"\s+", " ", t), "key": k, "status": status,
                           "evidence": text, "source": src})
        summary["s16"] = len(rows16)
    d.save(docx_path)

    # ---- traceability matrix + validation report (spec outputs C and D) ----
    try:
        summary["report"] = _write_report(docx_path, results, segs, entries, cites, ref, rows16, tlf_labels)
    except Exception:
        pass
    return summary


def _write_report(docx_path, results, segs, entries, cites, ref, rows16, tlf_labels) -> str:
    base = os.path.splitext(docx_path)[0] + "_S15_S16_traceability"
    docs = []
    for s in segs:
        idn = identify(s)
        docs.append({"type": s["type"], "file": _fname(results, s["doc"]), "pages": idn["pages"],
                     **{k: v for k, v in idn.items() if k not in ("type", "pages")}})
    matrix = []
    for n, e in enumerate(ref["cited"], 1):
        matrix.append({"id": f"R{n}", "source_type": e["source_type"], "page": e["page"], "type": "reference",
                       "title": e["text"][:120], "csr_section": "15", "status": "INCLUDED",
                       "reason": "cited in the CSR text", "review": "incomplete" if e["incomplete"] else ""})
    for e in ref["uncited"]:
        matrix.append({"id": "", "source_type": e["source_type"], "page": e["page"], "type": "reference",
                       "title": e["text"][:120], "csr_section": "-", "status": "EXCLUDED",
                       "reason": "listed in a source document but not cited in the CSR", "review": ""})
    for r in rows16:
        matrix.append({"id": r["key"], "source_type": "", "page": r["source"], "type": "appendix",
                       "title": r["appendix"], "csr_section": "16", "status": r["status"],
                       "reason": r["evidence"][:160], "review": "yes" if r["status"] != "PROVIDED" else ""})
    for lab in tlf_labels or []:
        matrix.append({"id": "", "source_type": "tlf", "page": "", "type": "table",
                       "title": (lab or "")[:120], "csr_section": "14 / body", "status": "EXCLUDED (from 16)",
                       "reason": "summary display -- belongs in Section 14 / main report, not Section 16", "review": ""})
    val = {
        "source_documents": len(docs),
        "reference_entries_found": len(entries),
        "citations_in_csr": len(cites),
        "references_included": len(ref["cited"]),
        "references_excluded_uncited": len(ref["uncited"]),
        "citations_without_reference": [c["text"] for c in ref["unmatched"]],
        "incomplete_references": [e["text"][:100] for e in ref["cited"] if e["incomplete"]],
        "appendix_status": {r["appendix"]: r["status"] for r in rows16},
    }
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump({"documents": docs, "matrix": matrix, "validation": val}, f, ensure_ascii=False, indent=2)
    L = ["# Section 15 / Section 16 — traceability and validation report", "",
         "## Source documents inspected", "", "| Type | File | Pages | Identity |", "|---|---|---|---|"]
    for x in docs:
        ident = ", ".join(f"{k}={v}" for k, v in x.items() if k not in ("type", "file", "pages", "amendments"))
        L.append(f"| {x['type']} | {x['file']} | {x['pages']} | {ident} |")
    L += ["", "## Section 15 — references", "",
          f"- Reference entries found in source documents: {len(entries)}",
          f"- Author-year citations found in the CSR text: {len(cites)}",
          f"- Included (cited): {len(ref['cited'])}",
          f"- Excluded (listed in a source but not cited in the CSR): {len(ref['uncited'])}",
          f"- Citations with NO matching source reference (REQUIRES REVIEW): "
          + (", ".join(c['text'] for c in ref['unmatched']) or "none"), ""]
    L += ["## Section 16 — appendix index", "", "| Template appendix | Status | Evidence | Source |", "|---|---|---|---|"]
    for r in rows16:
        L.append(f"| {r['appendix']} | {r['status']} | {r['evidence']} | {r['source']} |")
    L += ["", "## Content extraction and traceability matrix", "",
          "| ID | Source | Page | Type | Title | CSR section | Status | Reason | Review |",
          "|---|---|---|---|---|---|---|---|---|"]
    for m in matrix:
        L.append("| " + " | ".join(str(m[k]).replace("|", "/") for k in
                                    ("id", "source_type", "page", "type", "title", "csr_section", "status", "reason", "review")) + " |")
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return base + ".md"
