"""Minimal NVIDIA gemma-4-31b-it probe (docs-aligned payload)."""
import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

KEY = (os.getenv("NVIDIA_API_KEY") or "").strip()
URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = os.getenv("NVIDIA_MODEL", "google/gemma-4-31b-it")

payload = {
    "model": MODEL,
    "max_tokens": 64,
    "stream": False,
    "temperature": 0.2,
    "chat_template_kwargs": {"enable_thinking": False},
    "messages": [
        {"role": "user", "content": "Reply with exactly: NVIDIA_OK"},
    ],
}

h = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "Accept": "application/json"}
t0 = time.time()
r = httpx.post(URL, headers=h, json=payload, timeout=httpx.Timeout(900.0, connect=60.0))
dt = time.time() - t0
print("model:", MODEL)
print("status:", r.status_code, "sec:", round(dt, 1))
print((r.text or "")[:600])