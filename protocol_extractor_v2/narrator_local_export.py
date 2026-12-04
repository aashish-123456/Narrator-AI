"""Local (Windows + Microsoft Word) runner for a hybrid CSR export bundle.

Workflow
--------
1. The cloud app (Streamlit, Linux) runs upload → extraction → content build, then
   produces ``<slug>_export_bundle.zip`` via ``csr_export_bundle.make_bundle`` and
   offers it for download.
2. You run THIS script on your Windows machine (which has Word):

       run_local_export.cmd  <path-to-bundle.zip>
   or  <uv-python> narrator_local_export.py <path-to-bundle.zip>

   With no path it opens a file picker.  It rebuilds the final ``.docx`` by calling
   the *same* ``run_csr_word_export`` the in-app build uses, then opens it.

The bundle carries the exact export inputs (pickled) + the Word template.  Both ends
must be the same repo commit; a mismatch is warned about (``--force`` to proceed).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile


def _local_commit() -> str:
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        out = subprocess.run(["git", "-C", here, "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _pick_file() -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        path = filedialog.askopenfilename(
            title="Select CSR export bundle",
            filetypes=[("CSR export bundle", "*.zip"), ("All files", "*.*")],
        )
        root.destroy()
        return path or None
    except Exception:
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the CSR .docx locally from a cloud export bundle.")
    ap.add_argument("bundle", nargs="?", help="Path to <slug>_export_bundle.zip (omit to pick a file).")
    ap.add_argument("--force", action="store_true", help="Proceed even if the bundle's git commit differs from this checkout.")
    ap.add_argument("--no-open", action="store_true", help="Do not open the .docx when done.")
    args = ap.parse_args(argv)

    bundle_path = args.bundle or _pick_file()
    if not bundle_path:
        print("No bundle selected.", file=sys.stderr)
        return 2
    if not os.path.isfile(bundle_path):
        print(f"Bundle not found: {bundle_path}", file=sys.stderr)
        return 2

    try:
        import csr_export_bundle as ceb
    except Exception as e:
        print(f"Cannot import csr_export_bundle (run with the app interpreter + PYTHONPATH): {e}", file=sys.stderr)
        return 3

    data = ceb.load_bundle(bundle_path)
    manifest = data["manifest"]
    kwargs = data["kwargs"]
    session = dict(data.get("session_flags") or {})

    print(f"Bundle: slug={manifest.get('slug')}  created={manifest.get('created_utc')}")
    bcommit = manifest.get("git_commit", "unknown")
    lcommit = _local_commit()
    if bcommit != "unknown" and lcommit != "unknown" and bcommit != lcommit and not args.force:
        print(
            f"\nVERSION MISMATCH:\n  bundle commit: {bcommit}\n  local  commit: {lcommit}\n"
            "The bundle was built on a different code version; unpickling may fail or place "
            "content differently. Re-sync this checkout to the bundle's commit, or pass --force "
            "to try anyway.", file=sys.stderr)
        return 4

    # Point DEFAULT_TEMPLATE at the embedded template when present (portable to any
    # Windows+Word machine); otherwise fall back to this host's own DEFAULT_TEMPLATE.
    import csr_export as ce
    tpl_bytes = data.get("template_bytes")
    tpl_name = data.get("template_name") or "Clinical_Study_Report_template.doc"
    if tpl_bytes:
        tdir = tempfile.mkdtemp(prefix="narrator_tpl_")
        tpath = os.path.join(tdir, tpl_name)
        with open(tpath, "wb") as fh:
            fh.write(tpl_bytes)
        ce.DEFAULT_TEMPLATE = tpath
        print(f"Using embedded template: {tpath}")
    elif os.path.isfile(ce.DEFAULT_TEMPLATE):
        print(f"Using local template:    {ce.DEFAULT_TEMPLATE}")
    else:
        print(f"Template not found (embedded absent and local missing): {ce.DEFAULT_TEMPLATE}", file=sys.stderr)
        return 5

    import csr_composer_export as cce

    def _log(msg: str) -> None:
        print(f"  {msg}")

    def _prog(frac: float, msg: str = "") -> None:
        print(f"  [{int(float(frac) * 100):3d}%] {msg}")

    print("\nBuilding CSR .docx via Word (run_csr_word_export)…")
    try:
        result = cce.run_csr_word_export(session, log=_log, progress=_prog, **kwargs)
    except Exception as e:
        print(f"\nExport FAILED — {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    docx = (result or {}).get("csr_export", {}).get("docx") or (result or {}).get("docx")
    dlpath = (result or {}).get("download_path")
    out = dlpath or docx
    if not out:
        print(f"\nExport returned no .docx path. Result keys: {list((result or {}).keys())}", file=sys.stderr)
        return 1

    print(f"\nDONE → {out}")
    if not args.no_open and os.path.isfile(out):
        try:
            os.startfile(out)  # noqa: WPS421  (Windows only — opens in Word)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
