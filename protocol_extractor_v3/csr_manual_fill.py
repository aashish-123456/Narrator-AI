"""Writer-supplied text for CSR headings that the build left empty.

The catalog is the Zuality template tree (csr_rulebook.json). Each leaf heading
can hold typed draft text. Saving it does not approve the report and does not
set POPULATED.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

STATE_KEY = "csr_manual_fill"

# Session keys already used by dedicated editors. The catalog reads and writes
# those same keys so the writer is not asked twice.
LEGACY_TEXT_KEYS = {
    "9.1.2": "csr_sec912",
    "9.4.5": "csr_sec945",
    "9.8.1": "csr_sec981",
}

SKIP_IDS = {"cover", "signatures", "3"}
_RULEBOOK = Path(__file__).resolve().parent / "csr_tool" / "csr_rulebook.json"


def _norm_heading(text: str) -> str:
    cleaned = re.sub(r"^[\d\.]+\s*", "", (text or "").upper())
    return re.sub(r"[^A-Z0-9]", "", cleaned)


def _load_rulebook_sections() -> list[dict]:
    if not _RULEBOOK.is_file():
        return []
    data = json.loads(_RULEBOOK.read_text(encoding="utf-8"))
    return list(data.get("sections") or [])


def catalog() -> list[dict]:
    """Leaf headings the writer may fill. Parent-only rows are omitted."""
    out = []
    for sec in _load_rulebook_sections():
        sid = str(sec.get("id") or "")
        if not sid or sid in SKIP_IDS:
            continue
        purpose = str(sec.get("purpose") or "")
        if purpose.lower().startswith("parent heading"):
            continue
        out.append({
            "id": sid,
            "heading": sec.get("template_heading") or sid,
            "content_class": sec.get("content_class") or "",
            "purpose": purpose,
            "parent": sid.rsplit(".", 1)[0] if "." in sid else "",
        })
    return out


def _store(state: dict) -> dict:
    store = state.get(STATE_KEY)
    if not isinstance(store, dict):
        store = {}
        state[STATE_KEY] = store
    return store


def get_text(state: dict, section_id: str) -> str:
    legacy = LEGACY_TEXT_KEYS.get(section_id)
    if legacy:
        value = (state.get(legacy) or "").strip()
        if value:
            return value
    return (_store(state).get(section_id) or "").strip()


def set_text(state: dict, section_id: str, text: str) -> None:
    cleaned = (text or "").strip()
    legacy = LEGACY_TEXT_KEYS.get(section_id)
    if legacy:
        state[legacy] = cleaned
    store = _store(state)
    if cleaned:
        store[section_id] = cleaned
    else:
        store.pop(section_id, None)


def saved_texts(state: dict) -> dict[str, str]:
    """All writer-supplied heading texts, including the dedicated editor keys."""
    out = {sid: text for sid, text in _store(state).items() if (text or "").strip()}
    for sid, key in LEGACY_TEXT_KEYS.items():
        text = (state.get(key) or "").strip()
        if text:
            out[sid] = text
    return out


def _value_filled(obj) -> bool:
    if obj is None:
        return False
    if hasattr(obj, "filled"):
        return bool(obj.filled)
    text = getattr(obj, "value", obj)
    return bool(str(text or "").strip())


def is_populated(section_id: str, state: dict, *, page=None, synopsis=None,
                 tlf_items=None, soa=None, objectives=None, abbr_rows=None) -> bool:
    """True when the build already has something to put under this heading.

    Writer-supplied text is not counted here: an empty heading still offers the
    write box even after the writer has typed into it.
    """
    sid = section_id
    if sid in {"1"}:
        return bool(page is not None and getattr(page, "filled_count", 0))
    if sid == "2":
        return bool(synopsis is not None and getattr(synopsis, "filled_count", 0))
    if sid == "4":
        return bool(abbr_rows)
    if sid.startswith("5.") or sid == "5":
        return any(_node_has_body(n) for n in (state.get("csr_sec5_subs") or []))
    if sid == "6":
        return any(_node_has_body(n) for n in (state.get("csr_sec6_subs") or []))
    if page is None:
        page_ok = False
    else:
        page_ok = True
    if sid in {"7", "7.1"}:
        return page_ok and _value_filled(getattr(page, "introduction", None))
    if sid == "7.2":
        return page_ok and (
            _value_filled(getattr(page, "rationale", None))
            or _value_filled(getattr(page, "introduction", None))
        )
    if sid == "8":
        return bool(objectives)
    if sid == "9.1":
        return page_ok and _value_filled(getattr(page, "study_design", None))
    if sid == "9.1.1":
        return page_ok and (_value_filled(getattr(page, "study_timing", None)) or bool(soa))
    if sid == "9.1.2":
        return page_ok and _value_filled(getattr(page, "study_location", None))
    if sid == "9.2":
        return False
    if sid in {"9.3", "9.3.1"}:
        return page_ok and _value_filled(getattr(page, "inclusion", None))
    if sid == "9.3.2":
        return page_ok and _value_filled(getattr(page, "exclusion", None))
    treatments = getattr(page, "treatments", None) if page_ok else None
    treat_map = {
        "9.4.1": "treatments_administered",
        "9.4.2": "investigational_products",
        "9.4.3": "assignment_method",
        "9.4.4": "dose_selection",
        "9.4.6": "blinding",
        "9.4.7": "prior_concomitant",
        "9.4.8": "compliance",
    }
    if sid in treat_map and treatments:
        return _value_filled(treatments.get(treat_map[sid]))
    if sid == "9.5.1":
        return bool(soa)
    if sid.startswith("9.5.3"):
        return bool(state.get("csr_95_model"))
    pop10 = getattr(page, "study_population_10", None) if page_ok else None
    if sid == "10.1" and pop10:
        return _value_filled(pop10.get("disposition"))
    if sid == "10.2" and pop10:
        return _value_filled(pop10.get("protocol_deviations"))
    if sid.startswith(("10.", "11.", "12.")) or sid in {"10", "11", "12", "14"}:
        return bool(tlf_items)
    return False


def _node_has_body(node: dict) -> bool:
    if (node.get("body") or "").strip() or (node.get("title") or "").strip():
        return True
    return any(_node_has_body(c) for c in (node.get("children") or []))


def heading_predicate(heading: str):
    needle = _norm_heading(heading)

    def pred(text: str) -> bool:
        hay = _norm_heading(text)
        return bool(needle) and hay == needle

    return pred


def already_filled(placed: list[str], section_id: str) -> bool:
    """True when export already wrote extracted content for this heading."""
    prefix = f"{section_id} "
    for row in placed or []:
        if not (row == section_id or row.startswith(prefix)):
            continue
        low = row.lower()
        if any(tag in low for tag in (
            "no source", "not_stated", "data required", "pending",
        )):
            continue
        return True
    return False


def skip_export(section_id: str, *, sec5_subs=None, sec6_subs=None,
                sec912=None, sec945=None, sec981=None) -> bool:
    """Dedicated editors already write these headings when they have content."""
    if section_id.startswith("5") and any(_node_has_body(n) for n in (sec5_subs or [])):
        return True
    if section_id == "6" and any(_node_has_body(n) for n in (sec6_subs or [])):
        return True
    if section_id == "9.1.2" and (sec912 or "").strip():
        return True
    if section_id == "9.4.5" and (sec945 or "").strip():
        return True
    if section_id == "9.8.1" and (sec981 or "").strip():
        return True
    return False


def export_items(texts: dict[str, str], placed: list[str], *,
                 sec5_subs=None, sec6_subs=None, sec912=None, sec945=None,
                 sec981=None) -> list[tuple[str, str, str]]:
    """(section_id, heading, text) rows that should be inserted on export."""
    by_id = {row["id"]: row for row in catalog()}
    items = []
    for sid, text in (texts or {}).items():
        body = (text or "").strip()
        if not body:
            continue
        if skip_export(sid, sec5_subs=sec5_subs, sec6_subs=sec6_subs,
                       sec912=sec912, sec945=sec945, sec981=sec981):
            continue
        if already_filled(placed, sid):
            continue
        heading = (by_id.get(sid) or {}).get("heading") or sid
        items.append((sid, heading, body))
    items.sort(key=lambda row: [int(p) if p.isdigit() else p for p in row[0].split(".")])
    return items
