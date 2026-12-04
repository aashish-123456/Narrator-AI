"""One-off Ollama connectivity smoke test (loads protocol_extractor_v2 .env via pip_bridge)."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pip_bridge  # noqa: F401 — loads .env / LLM routing
from pip_api.adapters.llm import build_provider, gateway


async def main() -> None:
    ok, msg = pip_bridge.population_llm_status()
    print("population_llm_status:", ok, msg)
    p = build_provider()
    print("provider:", p.name, p.model)
    if not ok:
        sys.exit(1)
    try:
        r = await p.complete(
            system="You are a test harness. Reply with valid JSON only.",
            prompt='Return exactly: {"pong": "yes"}',
            max_tokens=128,
            json_object=True,
        )
        print("complete.text:", repr((r.text or "")[:500]))
        print("model:", r.model, "tokens in/out:", r.input_tokens, r.output_tokens)
        if not (r.text or "").strip():
            sys.exit(2)
    except Exception as exc:
        print("complete FAILED:", type(exc).__name__, exc)
        sys.exit(2)


if __name__ == "__main__":
    asyncio.run(main())
