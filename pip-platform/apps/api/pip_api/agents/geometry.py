"""Geometry for layout: normalisation, overlap, merging, reading order, coverage.

All bboxes in the system are normalised [x0, y0, x1, y1] in 0..1 of the page.
This is what lets the frontend overlay survive zoom, rotation and DPI changes
without recomputing anything server-side.
"""
from __future__ import annotations

BBox = list[float]


def normalise(rect, page_w: float, page_h: float) -> BBox:
    x0, y0, x1, y1 = rect
    if page_w <= 0 or page_h <= 0:
        return [0.0, 0.0, 0.0, 0.0]
    return [
        max(0.0, min(1.0, x0 / page_w)),
        max(0.0, min(1.0, y0 / page_h)),
        max(0.0, min(1.0, x1 / page_w)),
        max(0.0, min(1.0, y1 / page_h)),
    ]


def area(b: BBox) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def intersection(a: BBox, b: BBox) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def iou(a: BBox, b: BBox) -> float:
    inter = intersection(a, b)
    union = area(a) + area(b) - inter
    return inter / union if union > 0 else 0.0


def contained(inner: BBox, outer: BBox, threshold: float = 0.80) -> bool:
    """Is `inner` mostly inside `outer`? Used to attach words to layout blocks
    and to decide whether a detected element is already covered by a region."""
    a = area(inner)
    return a > 0 and intersection(inner, outer) / a >= threshold


def union_bbox(boxes: list[BBox]) -> BBox:
    if not boxes:
        return [0.0, 0.0, 0.0, 0.0]
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


def merge_overlapping(boxes: list[BBox], threshold: float = 0.30) -> list[BBox]:
    """Union-merge boxes that overlap above `threshold` IoU.

    Layout detectors routinely emit the same table twice (once from ruling
    lines, once from the text cluster). Merging before extraction is what stops
    the same content being extracted twice and inflating coverage past 100%.
    """
    out: list[BBox] = []
    for b in sorted(boxes, key=lambda x: -area(x)):
        for i, kept in enumerate(out):
            if iou(b, kept) > threshold or contained(b, kept, 0.85):
                out[i] = union_bbox([kept, b])
                break
        else:
            out.append(b)
    return out


def subtract_regions(target: BBox, others: list[BBox]) -> float:
    """Fraction of `target`'s area not covered by any box in `others`.

    This is the coverage engine's primitive: given a page's content area and the
    regions we actually extracted, what is left unaccounted for? Approximated on
    a grid, which is exact enough at the ~1% resolution the product reports and
    far cheaper than true polygon clipping.
    """
    if area(target) <= 0:
        return 0.0
    GRID = 60
    x0, y0, x1, y1 = target
    dx, dy = (x1 - x0) / GRID, (y1 - y0) / GRID
    if dx <= 0 or dy <= 0:
        return 0.0
    uncovered = 0
    for i in range(GRID):
        cx = x0 + (i + 0.5) * dx
        for j in range(GRID):
            cy = y0 + (j + 0.5) * dy
            if not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in others):
                uncovered += 1
    return uncovered / (GRID * GRID)


def reading_order(boxes: list[BBox], *, column_gap: float = 0.06) -> list[int]:
    """Return indices of `boxes` in human reading order.

    Detects multi-column layouts by clustering box x-midpoints; a naive top-to-
    bottom sort interleaves the two columns of a two-column protocol page and
    produces text that is grammatical nonsense. Within a column, sort top-down
    then left-right.
    """
    if not boxes:
        return []

    mids = sorted((b[0] + b[2]) / 2 for b in boxes)
    # Cut the page into columns wherever consecutive x-midpoints jump a gap.
    cuts: list[float] = []
    for a, b in zip(mids, mids[1:]):
        if b - a > column_gap:
            cuts.append((a + b) / 2)

    def column_of(b: BBox) -> int:
        mid = (b[0] + b[2]) / 2
        return sum(1 for c in cuts if mid > c)

    # Full-width elements (tables, figures spanning columns) must not be pushed
    # into a column bucket -- they belong at their vertical position in the flow.
    def key(i: int):
        b = boxes[i]
        spans_page = (b[2] - b[0]) > 0.72
        col = -1 if spans_page else column_of(b)
        return (col, round(b[1], 3), round(b[0], 3))

    ordered = sorted(range(len(boxes)), key=key)
    # Re-interleave full-width elements back into vertical position.
    full = [i for i in ordered if (boxes[i][2] - boxes[i][0]) > 0.72]
    rest = [i for i in ordered if i not in set(full)]
    if not full:
        return ordered
    merged: list[int] = []
    for i in rest:
        while full and boxes[full[0]][1] < boxes[i][1]:
            merged.append(full.pop(0))
        merged.append(i)
    merged.extend(full)
    return merged
