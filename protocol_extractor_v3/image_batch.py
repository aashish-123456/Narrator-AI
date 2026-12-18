"""Fit a scanned-page image inside a vision model's context, by band if needed.

v2 only. gemma4 (and most VLMs) turn an image into a fixed number of tokens per
tile, then "pan and scan" a large page into many tiles -- so a full-resolution
A4 scan can blow past the context window (observed: a single page overflowed by
~120k tokens). Two levers fix that without losing legibility:

  1. Downscale so the longest side fits a token budget. A page rendered at 150dpi
     is ~1240x1750; capping the long side well below that keeps the glyphs
     readable while cutting the tile count sharply.

  2. If the page is still too tall after the width cap (long schedule-of-
     assessments tables, dense CROI pages), slice it into overlapping horizontal
     bands. Each band is a separate model call; the overlap stops a line that
     falls on a cut from being lost. The caller stitches the transcripts back.

Everything here is pure PIL + bytes, so it is trivially testable and has no
dependency on the pipeline.
"""
from __future__ import annotations
import io

from PIL import Image

# Longest side a single tile-friendly image should have. gemma-class encoders
# tile at ~896px; keeping the width near one-to-two tiles bounds the token cost
# while leaving 10-11pt body text legible.
MAX_SIDE = 1100

# Once width is capped, a band taller than this is split. Chosen so width*height
# stays a small multiple of a tile, i.e. a bounded, safe token count per call.
BAND_MAX_H = 1300

# Vertical overlap between adjacent bands, so a text line sitting exactly on a
# cut appears whole in at least one band.
BAND_OVERLAP = 90


def _encode(img: Image.Image, quality: int = 82) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def prepare(image_bytes: bytes) -> list[bytes]:
    """Return one or more JPEG bands, each small enough for a single vision call.

    A page that already fits comes back as a single downscaled image, so the
    common case stays a single model call.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        # Not a decodable image -- hand it back untouched; the model call will
        # fail loudly rather than us silently dropping the page.
        return [image_bytes]

    img = img.convert("RGB")
    w, h = img.size

    # 1) Cap the width (the tile-count driver on a portrait page).
    if w > MAX_SIDE:
        scale = MAX_SIDE / w
        w, h = MAX_SIDE, max(1, round(h * scale))
        img = img.resize((w, h), Image.LANCZOS)

    # 2) Short enough after the width cap -> one call.
    if h <= BAND_MAX_H:
        return [_encode(img)]

    # 3) Otherwise slice into overlapping bands, top to bottom.
    bands: list[bytes] = []
    step = BAND_MAX_H - BAND_OVERLAP
    top = 0
    while top < h:
        bottom = min(top + BAND_MAX_H, h)
        bands.append(_encode(img.crop((0, top, w, bottom))))
        if bottom >= h:
            break
        top += step
    return bands


def stitch_markdown(pieces: list[str]) -> str:
    """Join per-band transcripts into one, dropping the seam overlap.

    Adjacent bands share ~90px, so the last lines of one band and the first lines
    of the next can repeat. A trailing/leading duplicate run is removed on a
    normalised-line basis; anything non-trivial that is uncertain is kept, because
    losing real content is worse than a rare repeated line a reviewer can delete.
    """
    pieces = [p.strip() for p in pieces if p and p.strip()]
    if not pieces:
        return ""
    if len(pieces) == 1:
        return pieces[0]

    def norm(line: str) -> str:
        return " ".join(line.split()).lower()

    out_lines = pieces[0].splitlines()
    for nxt in pieces[1:]:
        nxt_lines = nxt.splitlines()
        tail = [norm(x) for x in out_lines[-12:] if x.strip()]
        # Find the largest prefix of nxt that duplicates the end of out.
        best = 0
        for k in range(min(12, len(nxt_lines)), 0, -1):
            head = [norm(x) for x in nxt_lines[:k] if x.strip()]
            if head and head[0] in tail:
                # crude but effective: if the band's first real line reappears in
                # the previous tail, treat those k lines as the seam.
                best = k
                break
        out_lines.extend(nxt_lines[best:])
    return "\n".join(out_lines).strip()
