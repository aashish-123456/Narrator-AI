"""Column-position parser for pdftotext -layout TLF text -> clean rows (handles wrapped cells)."""
import re

def col_starts(lines, min_gap=2):
    """Column start positions = positions where, across lines, a non-space char follows >=min_gap spaces (or line start)."""
    width = max((len(l) for l in lines), default=0)
    occ = [0] * (width + 1)
    for l in lines:
        for m in re.finditer(r"(?:^|\s{%d,})(\S)" % min_gap, l):
            occ[m.start(1)] += 1
    # cluster positions within 3 chars, keep clusters supported by >=25% of lines
    cands = [i for i, c in enumerate(occ) if c]
    clusters, cur = [], []
    for i in cands:
        if cur and i - cur[-1] > 3:
            clusters.append(cur); cur = []
        cur.append(i)
    if cur: clusters.append(cur)
    need = max(2, int(0.25 * len(lines)))
    starts = [min(c) for c in clusters if sum(occ[i] for i in c) >= need]
    return starts

def split_line(l, starts):
    # No column positions detected (single-column / ruleless block): keep the whole line as one
    # cell rather than indexing into an empty cells list (was an IndexError).
    if not starts:
        return [l.strip()]
    cells = [""] * len(starts)
    for m in re.finditer(r"\S+(?: \S+)*", l):
        pos = m.start()
        k = max([i for i, s in enumerate(starts) if s <= pos + 2] or [0])
        if k >= len(cells):                       # clamp to the last column, never out of range
            k = len(cells) - 1
        cells[k] = (cells[k] + " " + m.group(0)).strip()
    return cells

def parse(lines, header_rows=1):
    lines = [l.rstrip() for l in lines if l.strip() and not re.fullmatch(r"\s*\d{1,2}\s*", l)]
    if not lines: return []
    starts = col_starts(lines)
    rows = []
    for l in lines:
        cells = split_line(l, starts)
        cont = (cells and cells[0] == "" and rows) or (rows and re.match(r"^\s*\[", l.strip()))
        # continuation line: first column empty -> append to previous row
        if cont:
            prev = rows[-1]
            for i, c in enumerate(cells):
                if c and i < len(prev):
                    prev[i] = (prev[i] + " " + c).strip()
        else:
            rows.append(cells)
    # drop empty columns -- robust to variable row widths (ragged rows / single-column fallback)
    ncol = max((len(r) for r in rows), default=0)
    keep = [i for i in range(ncol) if any(i < len(r) and r[i] for r in rows)]
    return [[(r[i] if i < len(r) else "") for i in keep] for r in rows]
