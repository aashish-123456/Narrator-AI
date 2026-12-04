"""Smoke-test NVIDIA integrate API (OpenAI-compatible) for Gemma 4 31B and fallbacks."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

API_KEY = (os.getenv("NVIDIA_API_KEY") or "").strip()
BASE = "https://integrate.api.nvidia.com/v1"

# Try common NVIDIA catalog slugs for Gemma 4 31B and near neighbors.
CANDIDATES = [
    os.getenv("NVIDIA_MODEL", "").strip(),
    "google/gemma-4-31b-it",
    "google/gemma-4-31b",
    "google/gemma-3-27b-it",
    "google/gemma-3-12b-it",
]
MODELS = [m for m in CANDIDATES if m]
# dedupe preserve order
seen: set[str] = set()
MODELS = [m for m in MODELS if not (m in seen or seen.add(m))]


def main() -> int:
    if not API_KEY:
        print("FAIL: NVIDIA_API_KEY missing in .env")
        return 1
    print("NVIDIA_API_KEY: set (len=%d)" % len(API_KEY))
    print("BASE:", BASE)

    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}

    with httpx.Client(timeout=120.0, headers=headers) as client:
        try:
            mr = client.get(f"{BASE}/models")
            if mr.status_code == 200:
                ids = [x.get("id") for x in (mr.json().get("data") or []) if x.get("id")]
                gemma = [i for i in ids if "gemma" in i.lower()]
                print("models (gemma*):", ", ".join(gemma[:25]) or "(none)")
                if gemma:
                    for g in gemma:
                        if "31" in g or "4" in g:
                            if g not in MODELS:
                                MODELS.insert(0, g)
            else:
                print("models list:", mr.status_code, (mr.text or "")[:200])
        except Exception as e:
            print("models list skipped:", type(e).__name__, e)

        ok_model = None
        for model in MODELS:
            payload = {
                "model": model,
                "messages": [
                    {"role": "user", "content": "Reply with exactly: NVIDIA_OK"},
                ],
                "max_tokens": 32,
                "temperature": 0,
            }
            t0 = time.time()
            try:
                r = client.post(f"{BASE}/chat/completions", json=payload)
            except Exception as e:
                print(f"--- {model}: ERROR {type(e).__name__}: {e}")
                continue
            dt = time.time() - t0
            if r.status_code != 200:
                err = (r.text or "")[:280]
                print(f"--- {model}: HTTP {r.status_code} in {dt:.1f}s")
                print("    ", err.replace("\n", " ")[:240])
                continue
            body = r.json()
            text = ""
            try:
                text = (body["choices"][0]["message"]["content"] or "").strip()
            except (KeyError, IndexError, TypeError):
                text = json.dumps(body)[:120]
            print(f"--- {model}: HTTP 200 in {dt:.1f}s reply={text!r}")
            if "NVIDIA_OK" in text.upper() or text:
                ok_model = model
                # JSON follow-up like CSR gateway
                payload2 = {
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": 'Return only JSON: {"csr_test": true}',
                        }
                    ],
                    "max_tokens": 64,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                }
                t1 = time.time()
                r2 = client.post(f"{BASE}/chat/completions", json=payload2)
                dt2 = time.time() - t1
                if r2.status_code == 200:
                    t2 = (r2.json()["choices"][0]["message"]["content"] or "").strip()
                    print(f"    json: {dt2:.1f}s {t2[:100]!r}")
                else:
                    print(f"    json: HTTP {r2.status_code} {(r2.text or '')[:160]}")
                break

        if ok_model:
            print("RESULT: PASS — use CSR_LLM_PROVIDER=nvidia and NVIDIA_MODEL=%s" % ok_model)
            return 0
        print("RESULT: FAIL — no candidate model responded on NVIDIA integrate API")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())