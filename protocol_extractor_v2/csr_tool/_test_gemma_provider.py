"""Smoke-test Google AI Studio or OpenRouter Gemma 4 26B routing."""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parents[0] / ".env")

import pip_bridge  # noqa: F401 — applies CSR_LLM_PROVIDER routing
from pip_api.adapters.llm import build_provider, gateway

async def main():
    route = os.getenv("CSR_LLM_ROUTE_STATUS", "?")
    gw = gateway()
    prov = gw.provider
    print(f"route={route} provider={prov.name} model={getattr(prov, 'model', '?')} "
          f"base={getattr(prov, 'base_url', '?')[:60]}")
    r = await gw.json(system="Reply with one JSON object.", prompt='Say {"ok": true}', max_tokens=64)
    print("json test data=", getattr(r, "data", None), "text=", (getattr(r, "text", "") or "")[:80])
    print("done")

if __name__ == "__main__":
    asyncio.run(main())