"""Hash §2/§4/§5/§6 export inputs (same path as run_phase36_15 build)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from scripts.run_phase36_15_end_to_end_acceptance import (  # noqa: E402
    PROTO,
    _build_package_like_ui,
)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def main() -> None:
    import pip_bridge

    proto = pip_bridge.extract_pdf(str(PROTO))
    sap = None
    built = _build_package_like_ui(proto, sap, [])
    synopsis = built["synopsis"]
    abbr = built["abbr_rows"]
    sec5 = built["sec5_subs"]
    pers = built["personnel"]

    import csr_sections_56 as s56
    import csr_synopsis

    syn_html_rows = []
    if synopsis is not None:
        for label, parts in csr_synopsis.SYNOPSIS_ROWS:
            syn_html_rows.append((label, str(parts)))

    sec5_md = s56.section5_markdown_for_export(sec5)
    sec6_md = s56.section6_personnel_markdown(pers)
    abbr_lines = [
        f"{getattr(r, 'abbrev', r[0] if isinstance(r, (list, tuple)) else '')}|"
        f"{getattr(r, 'definition', r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else '')}"
        for r in (abbr or [])
    ]

    report = {
        "sec2_synopsis_field_count": len(syn_html_rows),
        "sec2_sha256": _sha(json.dumps(syn_html_rows, sort_keys=True, default=str)),
        "sec4_abbr_count": len(abbr_lines),
        "sec4_sha256": _sha("\n".join(sorted(abbr_lines))),
        "sec5_sha256": _sha(sec5_md),
        "sec6_sha256": _sha(sec6_md),
    }
    out = Path(__file__).parent / "SECTION_246_BUILD_PAYLOAD_HASH.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
