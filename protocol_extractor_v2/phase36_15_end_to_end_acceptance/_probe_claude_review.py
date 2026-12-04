"""Smoke test: Claude Sonnet review path (Ollama draft → Sonnet QC)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pip_bridge  # noqa: F401
import csr_claude_review as rev


def main() -> int:
    print("claude_review.enabled:", rev.enabled())
    print("ollama_drafts_csr:", rev.ollama_drafts_csr())
    print("review_model:", os.getenv("CSR_REVIEW_MODEL", "(default sonnet)"))
    if not rev.enabled():
        print("SKIP: set ANTHROPIC_API_KEY and CSR_CLAUDE_REVIEW=1 (or use Ollama drafting)")
        return 1
    drafted = "A total of 47 males (61.0%) were enrolled."
    source = "| Sex | N | % |\n| Male | 41 | 54.6% |"
    fixed = rev.review_against("table", "probe table summary", drafted, source)
    print("drafted:", drafted)
    print("after review:", fixed)
    print("issues:", rev.issues())
    ok = fixed != drafted and bool(rev.issues())
    print("corrected:", ok)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
