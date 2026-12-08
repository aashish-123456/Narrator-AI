"""Lazy-loaded Hugging Face Gemma 4 multimodal (google/gemma-4-31B-it).

Used when LLM_PROVIDER=huggingface. One process-wide model load; inference runs in a
worker thread so asyncio callers stay responsive.
"""
from __future__ import annotations

import io
import logging
import os
import threading
from typing import Any

log = logging.getLogger("pip.hf_gemma")

_lock = threading.Lock()
_processor = None
_model = None


def model_id() -> str:
    return (os.getenv("HF_GEMMA_MODEL") or "google/gemma-4-31B-it").strip()


def hub_token() -> str | None:
    return (os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN") or "").strip() or None


def load_explicitly_allowed() -> bool:
    return os.getenv("HF_GEMMA_ALLOW_LOAD", "").strip().lower() in ("1", "true", "yes", "on")


def _ensure_loaded():
    global _processor, _model
    if _model is not None and _processor is not None:
        return _processor, _model
    with _lock:
        if _model is not None and _processor is not None:
            return _processor, _model
        if not load_explicitly_allowed():
            raise RuntimeError(
                "Hugging Face Gemma load blocked — full google/gemma-4-31B-it needs tens of GB "
                "(often 60GB+ RAM). Use local Ollama gemma4:31b instead, or set HF_GEMMA_ALLOW_LOAD=1 "
                "in .env only if you intend to download and load the full weights."
            )
        mid = model_id()
        log.info("Loading Hugging Face model %s (first call may take several minutes)", mid)
        from transformers import AutoModelForMultimodalLM, AutoProcessor

        tok = hub_token()
        kw: dict[str, Any] = {}
        if tok:
            kw["token"] = tok
        _processor = AutoProcessor.from_pretrained(mid, **kw)
        load_kw = dict(kw)
        load_kw["device_map"] = os.getenv("HF_GEMMA_DEVICE_MAP", "auto")
        dtype = (os.getenv("HF_GEMMA_DTYPE") or "auto").strip()
        if dtype and dtype != "auto":
            import torch

            load_kw["torch_dtype"] = getattr(torch, dtype, dtype)
        else:
            load_kw["dtype"] = "auto"
        _model = AutoModelForMultimodalLM.from_pretrained(mid, **load_kw)
        log.info("Hugging Face model %s ready on %s", mid, getattr(_model, "device", "?"))
        return _processor, _model


def generate_sync(
    *,
    system: str,
    prompt: str,
    images: list[bytes] | None = None,
    max_tokens: int = 4096,
    json_object: bool = False,
) -> tuple[str, str]:
    """Run one generation. Returns (text, model_id)."""
    from PIL import Image

    processor, model = _ensure_loaded()
    user_text = (prompt or "").strip()
    if json_object and "json" not in user_text.lower():
        user_text = user_text + "\n\nReply with one JSON object only."

    if images:
        content: list[dict] = []
        for raw in images:
            content.append({"type": "image", "image": Image.open(io.BytesIO(raw))})
        content.append({"type": "text", "text": user_text})
        user_msg: dict = {"role": "user", "content": content}
    else:
        user_msg = {"role": "user", "content": user_text}

    messages: list[dict] = []
    if (system or "").strip():
        messages.append({"role": "system", "content": system.strip()})
    messages.append(user_msg)

    inputs = processor.apply_chat_template(
        messages,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
        add_generation_prompt=True,
    )
    dev = getattr(model, "device", None)
    if dev is not None:
        inputs = {k: v.to(dev) if hasattr(v, "to") else v for k, v in inputs.items()}
    input_len = inputs["input_ids"].shape[-1]
    cap = int(os.getenv("HF_GEMMA_MAX_NEW_TOKENS", "") or max_tokens or 4096)
    outputs = model.generate(**inputs, max_new_tokens=min(cap, 8192))
    text = processor.decode(outputs[0][input_len:], skip_special_tokens=True)
    return text.strip(), model_id()