"""Repair the character-level damage PDFs inflict on extracted text. v2 only.

Four separate problems turn up in real clinical PDFs, and they have different
causes and different fixes. Measured on an actual extracted protocol:

1. PRIVATE-USE-AREA codepoints (679 x U+F0B7, plus U+F0A7 / U+F0D8 / U+F06D).
   Word writes bullets and symbols using the Symbol/Wingdings fonts, which have
   no real Unicode -- the glyphs land in the private-use block U+F020..U+F0FF.
   These are genuinely broken data: they render as boxes or nothing at all
   everywhere, in every application. Mapped back to real Unicode here.

2. HTML entities (`&gt;`, `&lt;`, `&amp;`) leaking into cell text, so a reader
   sees "&gt;3 mm" instead of ">3 mm". Unescaped.

3. Mojibake (`â€¢`, `â€™`, `â‰¥`, `Âº`) -- UTF-8 bytes decoded as Windows-1252.
   Repaired by reversing that decode, but only when the reversal is provably
   an improvement (see `_fix_mojibake`).

4. CSV without a byte-order mark. This one is NOT a data fault: the stored CSV
   is already correct UTF-8. Excel simply assumes the system codepage for a
   BOM-less file, so a correct `•` displays as `â€¢`. Adding a BOM makes Excel
   read it as UTF-8. Handled by `csv_with_bom`.
"""
from __future__ import annotations

import html as _html
import re
import unicodedata

# --- 1. Symbol / Wingdings glyphs that PDF writers dump into the private-use
# block. The low byte is the original font's character code, so U+F0B7 is
# Symbol character 0xB7, which is the bullet.
_PUA_MAP: dict[int, str] = {
    0xF0B7: "•",  # • bullet            (by far the most common)
    0xF0A7: "▪",  # ▪ small square bullet
    0xF0D8: "▪",  # ▪ sub-bullet variant
    0xF06D: "µ",  # µ micro sign (Symbol 'm' = mu, used in µg / µL)
    0xF0B3: "≥",  # ≥
    0xF0A3: "≤",  # ≤
    0xF0B1: "±",  # ±
    0xF0B0: "°",  # °
    0xF0AE: "→",  # →
    0xF0AC: "←",  # ←
    0xF0D7: "×",  # ×
    0xF0B8: "÷",  # ÷
    0xF0B4: "×",  # × (multiplication dot variant)
    0xF02D: "-",       # hyphen
    0xF020: " ",       # space
    0xF0A8: "▪",  # ▪
    0xF0FC: "✓",  # ✓ check (Wingdings)
    0xF0FE: "☑",  # ☑ checked box
    0xF06F: "□",  # □ empty box
}

# Anything else still in the private-use area. Codes at 0xF0A0 and above are
# almost always list markers or dingbats in these documents, so a bullet is the
# safe reading; below that they are letters/digits of a symbol alphabet, where
# guessing would invent content, so those are dropped instead.
_PUA_LO, _PUA_HI = 0xE000, 0xF8FF

_MOJIBAKE_MARKERS = ("â€", "Â°", "Âº", "â‰", "Ã©", "Ã¨", "â€™", "â€¢", "â„", "Â±")


def _fix_mojibake(s: str) -> str:
    """Undo a UTF-8 -> Windows-1252 misdecode, when that is what happened.

    Applied conservatively: the reversal has to actually round-trip AND leave
    fewer mojibake markers than it started with. Otherwise legitimate text that
    merely contains an accented character could be mangled by a bad guess.
    """
    if not any(m in s for m in _MOJIBAKE_MARKERS):
        return s
    try:
        repaired = s.encode("cp1252", errors="strict").decode("utf-8", errors="strict")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s
    before = sum(s.count(m) for m in _MOJIBAKE_MARKERS)
    after = sum(repaired.count(m) for m in _MOJIBAKE_MARKERS)
    return repaired if after < before else s


def _map_pua(s: str) -> str:
    if not any(_PUA_LO <= ord(c) <= _PUA_HI for c in s):
        return s
    out = []
    for c in s:
        o = ord(c)
        if not (_PUA_LO <= o <= _PUA_HI):
            out.append(c)
        elif o in _PUA_MAP:
            out.append(_PUA_MAP[o])
        elif o >= 0xF0A0:
            out.append("•")  # unmapped dingbat -> bullet
        # else: symbol-alphabet letter, dropped rather than guessed
    return "".join(out)


def clean_text(s: str) -> str:
    """Repair one string. Safe to call on anything, including empty values."""
    if not s or not isinstance(s, str):
        return s or ""

    s = _fix_mojibake(s)

    # Unescape HTML entities. Twice, because model output occasionally
    # double-escapes ("&amp;gt;" -> "&gt;" -> ">"), and a single pass would
    # leave "&gt;" sitting visibly in the cell.
    if "&" in s:
        s = _html.unescape(s)
        if "&" in s and re.search(r"&(?:gt|lt|amp|quot|apos|nbsp|#\d+);", s):
            s = _html.unescape(s)

    s = _map_pua(s)

    # A masculine-ordinal "º" straight after a number, or before F/C, is a
    # mis-encoded degree sign -- "59ºF" means 59°F. Fixed before normalising,
    # because NFKC would otherwise flatten "º" to a plain letter "o".
    s = re.sub(r"(?<=\d)\s*º", "°", s)
    s = re.sub(r"º(?=\s*[FC]\b)", "°", s)

    # NFC, deliberately NOT NFKC. NFKC is destructive for clinical text: it
    # rewrites "kg/m²" as "kg/m2", "µg" as "μg" (micro sign -> Greek mu) and
    # "º" as "o". NFC only composes combining marks, which is the part we want.
    s = unicodedata.normalize("NFC", s)

    # Ligatures PDF fonts emit as single glyphs; folded explicitly since NFC
    # leaves them alone and they break text search.
    for lig, plain in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"), ("ﬄ", "ffl")):
        if lig in s:
            s = s.replace(lig, plain)
    s = s.replace(" ", " ").replace(" ", " ").replace(" ", " ")
    s = "".join(c for c in s if c == "\n" or c == "\t" or ord(c) >= 32)
    return s.strip()


# Conventional footnote-marker sequence (Chicago order). PDFs frequently render
# these dagger/section symbols as U+FFFD (the replacement character) because the
# glyph carries no ToUnicode mapping -- the mark on the page is real, but its
# codepoint is lost. We cannot recover which symbol each one was, so we re-lay
# the standard sequence over the surviving placeholders instead.
_FN_SEQ = ("*", "†", "‡", "§", "¶", "#")
_REPLACEMENT = "�"


def normalize_footnote_markers(s: str) -> str:
    """Turn stray U+FFFD placeholders in a footnote back into footnote symbols.

    The nth placeholder becomes the nth symbol of the conventional sequence. If a
    real marker (e.g. a leading "*") already survives ahead of the first
    placeholder, we resume the sequence just after it -- so "*A; �B; �C" reads
    "*A; †B; ‡C" rather than restarting at "*". Purely footnote-scoped: applied to
    an already-isolated footnote string, never to arbitrary body text.
    """
    if not s or _REPLACEMENT not in s:
        return s
    head = s.split(_REPLACEMENT, 1)[0]
    start = 0
    for i, sym in enumerate(_FN_SEQ):
        if sym in head:
            start = i + 1
    out, idx = [], start
    for ch in s:
        if ch == _REPLACEMENT:
            out.append(_FN_SEQ[idx] if idx < len(_FN_SEQ) else _FN_SEQ[-1])
            idx += 1
        else:
            out.append(ch)
    # A placeholder glued to its note ("†Only 1…") is fine, but collapse any
    # double spaces the substitution may leave around a freed marker.
    return re.sub(r"[ \t]{2,}", " ", "".join(out))


# Bullet glyphs that mark a list item, after PUA mapping has run.
_BULLETS = "•▪◦‣●○"

# A bullet sitting mid-line, i.e. with text before it on the same line.
_INLINE_BULLET = re.compile(rf"(?<=\S)[ \t]*([{_BULLETS}])[ \t]*")
# A bullet that opens a line, so the marker and its text get one clean space.
_LEADING_BULLET = re.compile(rf"^[ \t]*([{_BULLETS}])[ \t]*", re.M)


def split_bullets(s: str) -> str:
    """Put every bullet on its own line.

    Two different things flatten these lists, and both end up looking the same:
    the PDF may set a whole list on one line, and our own paragraph handling
    unwraps hard line breaks (correct for prose, wrong for a list). Rather than
    guess which happened, this normalises the end state -- a bullet with text
    before it on the same line always starts a new line.
    """
    if not s or not any(b in s for b in _BULLETS):
        return s
    s = _INLINE_BULLET.sub(r"\n\1 ", s)
    s = _LEADING_BULLET.sub(r"\1 ", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


# A line that begins a list item: bullet glyph, or "a)" / "1." style enumerator.
_STARTS_ITEM = re.compile(rf"^\s*(?:[{_BULLETS}]|[-*]\s|\(?[A-Za-z0-9]{{1,3}}[.)]\s)")
# A short "Label:" opening a line -- a real break in the content, not a wrap.
_STARTS_LABEL = re.compile(r"^[A-Z][A-Za-z0-9 /&'-]{0,30}:")
# The previous line genuinely ended something.
_ENDS_UNIT = re.compile(r"[.!?:;]$")


def unwrap_lines(s: str) -> str:
    """Join line breaks the PDF inserted mid-sentence; keep the meaningful ones.

    A PDF wraps text to the column width, so "…Topical Solution 45% in\\nsubjects
    with common warts." is one sentence broken by layout, not by intent. Those
    have to be rejoined or the output reads as ragged fragments.

    A break is KEPT when the next line starts a list item or a "Label:", or when
    the previous line ended on sentence punctuation -- those carry meaning. This
    is also what repairs a wrapped bullet: "• …for new\\nwarts" rejoins, because
    "warts" starts neither an item nor a label.
    """
    if "\n" not in s:
        return s

    out: list[str] = []
    for raw in s.split("\n"):
        line = raw.strip()
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        if (
            not line
            or not prev
            or _STARTS_ITEM.match(line)
            or _STARTS_LABEL.match(line)
            or _ENDS_UNIT.search(prev)
        ):
            out.append(line)
        elif prev.endswith("-") and not prev.endswith(("--", " -")):
            out[-1] = prev[:-1] + line          # de-hyphenate across the wrap
        else:
            out[-1] = f"{prev} {line}"          # ordinary hard-wrap -> join
    return "\n".join(out).strip()


def tidy_cell(v) -> str:
    """Full treatment for one table cell: characters, bullets, then unwrapping."""
    return unwrap_lines(split_bullets(clean_text("" if v is None else str(v))))


def clean_cells(rows) -> list[list[str]]:
    return [[tidy_cell(c) for c in row] for row in rows]


def grid_to_markdown(headers: list, rows: list) -> str:
    """Markdown table whose cells keep their line breaks as <br>.

    A Markdown table row is line-delimited, so a literal newline inside a cell
    would break the table. `<br>` is the only way to keep a bulleted cell
    readable, and every Markdown renderer honours it inside a table.
    """
    ncols = len(headers) or (len(rows[0]) if rows else 0)
    if not ncols:
        return ""

    def cell(v) -> str:
        # tidy_cell first: an old grid still holds the PDF's raw hard-wraps, and
        # turning those straight into <br> would render prose as fragments.
        v = tidy_cell(v)
        return v.replace("|", "\\|").replace("\r\n", "\n").replace("\n", "<br>")

    out = []
    if headers:
        out.append("| " + " | ".join(cell(h) for h in headers) + " |")
        # Alignment: the first column (row labels) left, every other column centred.
        aligns = [" :--- "] + [" :---: "] * (ncols - 1)
        out.append("|" + "|".join(aligns) + "|")
    for r in rows:
        cells = [cell(r[j]) if j < len(r) else "" for j in range(ncols)]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def grid_to_html(headers: list, rows: list) -> str:
    """HTML table whose cells keep their line breaks (HTML collapses raw \\n)."""
    import html as _h

    ncols = len(headers) or (len(rows[0]) if rows else 0)
    if not ncols:
        return ""

    def cell(v) -> str:
        return _h.escape(tidy_cell(v)).replace("\r\n", "\n").replace("\n", "<br>")

    # First column (row labels) left-aligned, every other column centred.
    def _al(j: int) -> str:
        return "left" if j == 0 else "center"

    parts = ["<table>"]
    if headers:
        # Headers all centred (incl. first column); data keeps the first column left.
        parts.append(
            "<thead><tr>"
            + "".join(f"<th style='text-align:center'>{cell(h)}</th>"
                      for h in headers)
            + "</tr></thead>"
        )
    parts.append("<tbody>")
    for r in rows:
        tds = "".join(f"<td style='text-align:{_al(j)}'>{cell(r[j]) if j < len(r) else ''}</td>"
                      for j in range(ncols))
        parts.append(f"<tr>{tds}</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def csv_with_bom(csv_text: str) -> str:
    """Prefix a UTF-8 BOM so Excel opens the file as UTF-8.

    Without it Excel falls back to the system codepage and renders correct UTF-8
    bullets as `â€¢`. The BOM is invisible to pandas, R and every text editor.
    """
    if not csv_text or csv_text.startswith("﻿"):
        return csv_text
    return "﻿" + csv_text
