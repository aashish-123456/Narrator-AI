"""Quick check: Hugging Face Gemma 4 loads and answers one text prompt."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT.parent / "pip-platform" / "apps" / "api"
sys.path.insert(0, str(API))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parent / ".env")

from pip_api.adapters.hf_gemma import generate_sync, model_id


def main() -> None:
    print("Model:", model_id())
    text, mid = generate_sync(
        system="You are a helpful assistant.",
        prompt='Reply with JSON only: {"ok": true}',
        max_tokens=64,
        json_object=True,
    )
    print("Response:", text[:500])
    print("Loaded:", mid)


if __name__ == "__main__":
    main()