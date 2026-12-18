"""One-off: replace bare except Exception: pass with csr_exc.swallow (idempotent)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = (
    "/tests_",
    "/test_",
    "_probe.py",
    "_restored.py",
    "/oncology_",
    "/phase36",
    "/phase37",
    "/.venv",
)
PAT = re.compile(r"except Exception:\n([ \t]+)pass\b", re.M)
IMPORT_LINE = "from csr_exc import swallow\n"


def main() -> int:
    total = 0
    paths = sorted(ROOT.rglob("*.py"))
    for p in paths:
        rel = p.relative_to(ROOT).as_posix()
        if any(s in f"/{rel}" for s in SKIP_PARTS):
            continue
        if rel.endswith("_codemod_swallow.py"):
            continue
        text = p.read_text(encoding="utf-8")
        tag = rel.replace("\\", "/").removesuffix(".py")

        def repl(m: re.Match[str]) -> str:
            ind = m.group(1)
            return f'except Exception as _csr_exc:\n{ind}swallow(_csr_exc, "{tag}")'

        new, n = PAT.subn(repl, text)
        if n == 0:
            continue
        if "from csr_exc import swallow" not in new:
            lines = new.splitlines(keepends=True)
            ins = 0
            for i, line in enumerate(lines):
                if line.startswith("import ") or line.startswith("from "):
                    ins = i + 1
            lines.insert(ins, IMPORT_LINE)
            new = "".join(lines)
        p.write_text(new, encoding="utf-8")
        print(f"{rel}: {n}")
        total += n
    print(f"total replacements: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())