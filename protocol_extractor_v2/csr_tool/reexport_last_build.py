"""Re-run ONLY the Word export of the last CSR build from its saved inputs (no re-extraction, no
re-generation of summaries/figures).

Every export snapshots its exact inputs to csr_tool/_last_fill_inputs.pkl (csr_export.fill_template).
If Word crashed after a long build, run this instead of rebuilding in the app:

    cd protocol_extractor_v2
    python csr_tool/reexport_last_build.py            # uses csr_tool/_last_fill_inputs.pkl
    python csr_tool/reexport_last_build.py other.pkl  # or a specific snapshot

The finished document is copied to ~/Downloads/<name>_REEXPORT_<timestamp>.docx.
Do not run while the app is exporting (never two Word sessions at once).
"""
from __future__ import annotations

import os
import pickle
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def main() -> int:
    snap_path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "_last_fill_inputs.pkl"
    if not snap_path.is_file():
        print(f"No saved export inputs at {snap_path}")
        return 2
    # Keep the snapshot we are replaying (fill_template would otherwise overwrite it).
    os.environ["CSR_SNAPSHOT_FILL_INPUTS"] = "0"
    import pip_bridge  # noqa: F401  -- loads .env + NVIDIA/Gemini routing like the app does
    import csr_speed
    import csr_export as ce

    csr_speed.apply_build_env(session={})
    with open(snap_path, "rb") as f:
        kw = pickle.load(f)          # local file written by this tool
    print(f"Loaded {snap_path.name} ({time.ctime(snap_path.stat().st_mtime)}): "
          f"{len(kw.get('tlf_items') or [])} TLF items, {len(kw.get('figures') or [])} figures")
    out_dir = kw.get("out_dir") or str(HERE / "reexport_out")
    os.makedirs(out_dir, exist_ok=True)
    kw["out_dir"] = out_dir
    if not os.path.isfile(str(kw.get("template_path") or "")):
        kw["template_path"] = ce.DEFAULT_TEMPLATE
    kw.pop("export_pdf", None)
    t0 = time.time()
    res = ce.fill_template(export_pdf=False,
                           on_build_phase=lambda m, fr=None: print(f"  [{(fr or 0) * 100:3.0f}%] {m}",
                                                                   flush=True),
                           **kw)
    if not res or not res.get("docx"):
        print("Export returned no document.")
        return 1
    tag = "_PARTIAL" if res.get("partial") else ""
    dst = Path.home() / "Downloads" / (
        f"{kw.get('out_basename') or 'CSR'}_REEXPORT_{datetime.now():%Y%m%d_%H%M%S}{tag}.docx")
    shutil.copy2(res["docx"], dst)
    print(f"Done in {(time.time() - t0) / 60:.1f} min -> {dst}")
    if res.get("partial"):
        print(f"NOTE: Word crashed again; this is the checkpoint saved at '{res.get('partial_stage')}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
