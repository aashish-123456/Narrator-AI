"""DOCX comparison utilities for the acceptance harness (P0).

Two complementary views (requirement 6 — capture BOTH):

1. Binary hash  : SHA-256 over the raw .docx bytes. Detects *any* change,
                  including non-deterministic repackaging (zip mtimes, part
                  ordering). Use for an exact-match assertion when the build is
                  known to be byte-reproducible.

2. Structural   : a normalized digest of the document's *content* parsed from
                  the packaged XML (word/document.xml + headers/footers), with
                  volatile noise removed (whitespace runs, revision ids, zip
                  metadata). Two builds that are byte-different but structurally
                  identical (e.g. re-zipped) compare equal here; a real content
                  change does not.

Pure stdlib + optional lxml; no COM, no production imports. Safe to run under the
faithful interpreter (venv PYTHONPATH) which lacks pywin32.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# binary
# ---------------------------------------------------------------------------

def binary_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# structural
# ---------------------------------------------------------------------------

# XML parts whose text content defines the document the reader sees.
_CONTENT_PARTS_RE = re.compile(
    r"^word/(document\.xml|header\d*\.xml|footer\d*\.xml|footnotes\.xml|endnotes\.xml)$"
)

# Volatile attributes that differ between otherwise-identical builds.
_VOLATILE_ATTR_RE = re.compile(
    r'\s+(?:w:rsid\w*|w:rsidR\w*|w14:paraId|w14:textId|w:id)="[^"]*"'
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _part_text(raw: bytes) -> str:
    """Strip tags + volatile attrs, collapse whitespace -> visible text stream."""
    try:
        xml = raw.decode("utf-8", "replace")
    except Exception:
        xml = raw.decode("latin-1", "replace")
    xml = _VOLATILE_ATTR_RE.sub("", xml)
    # Keep paragraph/row/cell boundaries as separators so reordered content is
    # not accidentally equal after tag stripping.
    xml = re.sub(r"<w:p[ >]", "\n<w:p>", xml)
    xml = re.sub(r"<w:tr[ >]", "\n<w:tr>", xml)
    xml = re.sub(r"<w:tc[ >]", " <w:tc>", xml)
    text = _TAG_RE.sub("", xml)
    return _WS_RE.sub(" ", text).strip()


@dataclass
class StructuralDigest:
    part_hashes: dict = field(default_factory=dict)  # part name -> sha256(text)
    combined: str = ""                               # sha256 over all content text
    text_len: int = 0
    para_count: int = 0

    def to_dict(self) -> dict:
        return {
            "combined": self.combined,
            "text_len": self.text_len,
            "para_count": self.para_count,
            "part_hashes": dict(self.part_hashes),
        }


def structural_digest(path: str) -> StructuralDigest:
    d = StructuralDigest()
    pieces: list[str] = []
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist()):
            if not _CONTENT_PARTS_RE.match(name):
                continue
            text = _part_text(z.read(name))
            d.part_hashes[name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            pieces.append(f"@@{name}@@\n{text}")
            if name == "word/document.xml":
                d.para_count = text.count("<w:p>") if "<w:p>" in text else text.count("\n") + 1
    blob = "\n".join(pieces)
    d.text_len = len(blob)
    d.combined = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    return d


@dataclass
class Comparison:
    binary_equal: bool
    structural_equal: bool
    left_binary: str
    right_binary: str
    left_struct: str
    right_struct: str
    differing_parts: list = field(default_factory=list)

    @property
    def equal(self) -> bool:
        return self.binary_equal and self.structural_equal

    def summary(self) -> str:
        if self.binary_equal:
            return "IDENTICAL (binary)"
        if self.structural_equal:
            return "structurally identical (binary differs — repackaging only)"
        return f"CONTENT DIFFERS in parts: {', '.join(self.differing_parts) or '(part set changed)'}"


def compare(left_path: str, right_path: str) -> Comparison:
    lb, rb = binary_sha256(left_path), binary_sha256(right_path)
    ld, rd = structural_digest(left_path), structural_digest(right_path)
    differing = []
    all_parts = sorted(set(ld.part_hashes) | set(rd.part_hashes))
    for p in all_parts:
        if ld.part_hashes.get(p) != rd.part_hashes.get(p):
            differing.append(p)
    return Comparison(
        binary_equal=(lb == rb),
        structural_equal=(ld.combined == rd.combined),
        left_binary=lb,
        right_binary=rb,
        left_struct=ld.combined,
        right_struct=rd.combined,
        differing_parts=differing,
    )
