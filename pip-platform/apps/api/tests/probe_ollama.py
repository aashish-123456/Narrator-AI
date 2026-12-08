"""Probe the Ollama OpenAI-compatible endpoint directly.

Isolates the LLM integration from the pipeline: if these calls work, the bug is
ours; if they fail here too, it is the endpoint or the model.
"""
from __future__ import annotations

import asyncio
import base64
import sys

import fitz
from openai import AsyncOpenAI

BASE = "http://localhost:11434/v1"
MODEL = "llama3.2-vision:11b"


async def main() -> None:
    client = AsyncOpenAI(api_key="ollama", base_url=BASE, timeout=600)

    print("=" * 70)
    print("TEST 1 — text only, no max_tokens")
    print("=" * 70)
    try:
        r = await client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": "Reply with exactly: {\"ok\": true}"}],
        )
        print("finish_reason:", r.choices[0].finish_reason)
        print("content:", repr(r.choices[0].message.content))
    except Exception as e:
        print("FAILED:", type(e).__name__, e)

    print()
    print("=" * 70)
    print("TEST 2 — text only, WITH system + max_tokens (what the agents send)")
    print("=" * 70)
    try:
        r = await client.chat.completions.create(
            model=MODEL,
            max_tokens=300,
            messages=[
                {"role": "system", "content": "Reply with one JSON object only."},
                {"role": "user", "content": [
                    {"type": "text", "text": 'Return {"document_type":"protocol","confidence":90}'}
                ]},
            ],
        )
        print("finish_reason:", r.choices[0].finish_reason)
        print("content:", repr(r.choices[0].message.content))
    except Exception as e:
        print("FAILED:", type(e).__name__, e)

    print()
    print("=" * 70)
    print("TEST 3 — VISION: a real page image (the CONSORT flowchart, page 5)")
    print("=" * 70)
    doc = fitz.open("var/sample_protocol.pdf")
    png = doc[4].get_pixmap(dpi=150).tobytes("png")
    doc.close()
    print(f"image: {len(png):,} bytes")
    b64 = base64.b64encode(png).decode()
    try:
        r = await client.chat.completions.create(
            model=MODEL,
            max_tokens=800,
            messages=[
                {"role": "system", "content": "Reply with one JSON object only."},
                {"role": "user", "content": [
                    {"type": "text", "text": "Describe this image in JSON: {\"description\": \"...\"}"},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ]},
            ],
        )
        print("finish_reason:", r.choices[0].finish_reason)
        print("content:", repr(r.choices[0].message.content)[:1500])
    except Exception as e:
        print("FAILED:", type(e).__name__, e)


if __name__ == "__main__":
    asyncio.run(main())
