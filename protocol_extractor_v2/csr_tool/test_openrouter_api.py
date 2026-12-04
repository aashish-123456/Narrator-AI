"""Quick OpenRouter connectivity test for CSR_LLM_PROVIDER=openrouter."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def main() -> int:
    import pip_bridge
    from pip_bridge import provider_info, population_llm_status

    ok, detail = population_llm_status()
    info = provider_info()
    route = os.environ.get("CSR_LLM_ROUTE_STATUS", "?")
    model = os.environ.get("OPENROUTER_MODEL") or os.environ.get("OLLAMA_CHAT_MODEL", "?")
    key = bool(os.environ.get("OPENROUTER_API_KEY", "").strip())
    print("CSR_LLM_ROUTE_STATUS:", route)
    print("OPENROUTER_MODEL:", model)
    print("OPENROUTER_API_KEY set:", key)
    print("provider_info:", json.dumps(info, indent=2))
    print("population_llm_status:", ok, "—", detail)
    if not ok or not key:
        print("FAIL — fix .env (CSR_LLM_PROVIDER=openrouter, OPENROUTER_API_KEY, OPENROUTER_MODEL)")
        return 1
    try:
        import httpx

        model = os.environ.get("OPENROUTER_MODEL", "google/gemma-4-31b-it")
        r = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Reply with one word: OK"}],
                "max_tokens": 16,
            },
            timeout=60.0,
        )
        r.raise_for_status()
        data = r.json()
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        print("chat ping:", (text or "").strip()[:120])
        print("PASS — OpenRouter model responded.")
        return 0
    except Exception as e:
        print(f"FAIL — chat ping: {type(e).__name__}: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())