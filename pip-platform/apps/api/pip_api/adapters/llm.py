"""Provider-pluggable LLM layer (Claude + OpenAI), used only as an escalation path.

Design rules that matter for cost and correctness:

1. The deterministic pipeline runs first. The LLM is called only when a
   confidence floor is breached or a region is inherently visual (a flowchart
   has no text layer to parse). Escalations are counted per document and hard
   capped -- an adversarial PDF cannot run up an unbounded bill.
2. Every agent asks for strict JSON and we parse defensively: models sometimes
   wrap JSON in prose or fences regardless of instructions, so `_coerce_json`
   salvages the object rather than failing the region.
3. Token usage and cost are returned with every call so `agent_runs` can carry
   real per-document cost analytics instead of an estimate.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..config import get_settings

log = logging.getLogger("pip.llm")
settings = get_settings()

# USD per 1M tokens (input, output). Update alongside provider pricing changes.
_PRICING = {
    "claude-opus-4-8": (5.00, 25.00),
    "claude-sonnet-5": (3.00, 15.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
}


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    data: dict | None = field(default=None)  # parsed JSON, when the caller asked for it


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    async def complete(
        self, *, system: str, prompt: str, images: list[bytes] | None = None, max_tokens: int = 4096
    ) -> LLMResponse: ...

    def _cost(self, i: int, o: int) -> float:
        pi, po = _PRICING.get(self.model, (0.0, 0.0))
        return (i / 1e6) * pi + (o / 1e6) * po


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str):
        from anthropic import AsyncAnthropic

        self.model = model
        self._client = AsyncAnthropic(api_key=api_key, timeout=settings.llm_timeout_seconds)

    async def complete(
        self, *, system, prompt, images=None, max_tokens=4096, json_object: bool = False, **_
    ) -> LLMResponse:
        content: list[dict] = []
        for img in images or []:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": _image_media_type(img),
                        "data": base64.b64encode(img).decode(),
                    },
                }
            )
        user_prompt = prompt or ""
        if json_object and "json" not in user_prompt.lower():
            user_prompt = user_prompt + "\n\nReply with one JSON object only."
        content.append({"type": "text", "text": user_prompt})

        msg = await self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text")
        i, o = msg.usage.input_tokens, msg.usage.output_tokens
        return LLMResponse(text, self.name, self.model, i, o, self._cost(i, o))


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str):
        from openai import AsyncOpenAI

        self.model = model
        self._client = AsyncOpenAI(api_key=api_key, timeout=settings.llm_timeout_seconds)

    async def complete(self, *, system, prompt, images=None, max_tokens=4096) -> LLMResponse:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for img in images or []:
            b64 = base64.b64encode(img).decode()
            mime = _image_media_type(img)
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
            )

        resp = await self._client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        )
        text = resp.choices[0].message.content or ""
        u = resp.usage
        i, o = (u.prompt_tokens, u.completion_tokens) if u else (0, 0)
        return LLMResponse(text, self.name, self.model, i, o, self._cost(i, o))


class OllamaProvider(LLMProvider):
    """Local models via Ollama. Zero marginal cost, and no document bytes ever
    leave the machine -- which for clinical protocols is often the deciding
    factor rather than a nice-to-have.

    Ollama serves an OpenAI-compatible API at /v1, so this reuses the OpenAI
    client with a different base_url instead of being a separate integration.
    Two things genuinely differ and are handled here:

      * No API key is required, but the OpenAI client insists on one -> dummy.
      * Local models honour `format=json` far less reliably than the frontier
        APIs, so the JSON salvage in `_coerce_json` does real work on this path.
    """

    name = "ollama"

    def __init__(self, model: str, base_url: str, api_key: str | None = None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _get_client(self):
        from openai import AsyncOpenAI
        # A HOSTED endpoint (e.g. NVIDIA integrate.api.nvidia.com) must NOT inherit the local-Ollama
        # 600s timeout: a single slow/stalled hosted call would otherwise wall the whole build for
        # minutes (and retries compound it). Hosted calls use the cloud timeout (llm_timeout_seconds,
        # ~90s); only a genuine local Ollama server — where large models legitimately need minutes —
        # keeps the long ollama_timeout_seconds. NVIDIA therefore runs purely as a hosted
        # OpenAI-compatible endpoint, never on the local-Ollama path or its timeout.
        _timeout = (settings.ollama_timeout_seconds
                    if _local_ollama(self.base_url)
                    else settings.llm_timeout_seconds)
        return AsyncOpenAI(
            api_key=self.api_key or "ollama",
            base_url=self.base_url + "/v1",
            timeout=_timeout,
        )

    async def complete(self, *, system, prompt, images=None, max_tokens=4096, think=None, json_object: bool = False) -> LLMResponse:
        # A local Gemma 4 call keeps its answer in the native content field
        # when thinking is off. The OpenAI-compatible route leaves that answer
        # in an unread reasoning field, so local extraction and assembly both
        # use the native chat API. A hosted endpoint stays on the existing route.
        if _local_ollama(self.base_url):
            resolved_think = False if think is None else think
            return await asyncio.to_thread(
                self._native_complete, system, prompt, max_tokens, resolved_think, json_object, images
            )
        return await self._openai_complete(system=system, prompt=prompt, images=images, max_tokens=max_tokens, json_object=json_object)

    async def _openai_complete(self, *, system, prompt, images=None, max_tokens=4096, json_object=False) -> LLMResponse:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for img in _nonempty_images(images):
            b64 = base64.b64encode(img).decode()
            mime = _image_media_type(img)
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
            )

        client = self._get_client()
        kwargs: dict = {}
        if json_object:
            kwargs["response_format"] = {"type": "json_object"}
        # NVIDIA reasoning models (gemma-4, nemotron-vl) hang or waste the token budget
        # on reasoning unless thinking is disabled; big TLF tables also need output room
        # so the JSON answer is not truncated mid-object (-> "unparseable JSON").
        if "integrate.api.nvidia.com" in (self.base_url or "").lower():
            kwargs.setdefault("extra_body", {})["chat_template_kwargs"] = {"enable_thinking": False}
            max_tokens = max(max_tokens, 6144)
        try:
            resp = await client.chat.completions.create(
                model=self.model,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                **kwargs,
            )
        finally:
            await client.close()
        text = resp.choices[0].message.content or ""
        u = resp.usage
        i, o = (u.prompt_tokens, u.completion_tokens) if u else (0, 0)
        # Local inference: tokens are tracked for the dashboard, cost is genuinely
        # zero. Reporting a fake dollar figure here would be worse than a zero.
        return LLMResponse(text, self.name, self.model, i, o, cost_usd=0.0)

    def _native_complete(self, system: str, prompt: str, max_tokens: int, think, json_object: bool, images=None) -> LLMResponse:
        root = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        imgs = _nonempty_images(images)
        user: dict = {"role": "user", "content": prompt}
        if imgs:
            user["images"] = [base64.b64encode(img).decode() for img in imgs]
        options = {"num_predict": min(max_tokens, 700) if imgs else max_tokens}
        if imgs:
            options["num_ctx"] = settings.ollama_image_num_ctx
        # Ollama's keep_alive is a Go duration: a bare number means seconds (-1 = forever),
        # a unit string like "30m" is also valid, but a unitless STRING ("-1") is rejected (400).
        # So coerce a plain-integer config to an int and leave real duration strings alone.
        _keep_alive: object = settings.ollama_keep_alive
        try:
            _keep_alive = int(_keep_alive)
        except (TypeError, ValueError):
            pass
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                user,
            ],
            "options": options,
            # Keep the (18-20 GB for 31B) model resident between calls so a build of ~120
            # serial local calls never pays the reload tax. -1 = load forever; see
            # Settings.ollama_keep_alive. This is the single highest-value local speedup.
            "keep_alive": _keep_alive,
        }
        if think is not None:
            payload["think"] = bool(think)
        if json_object:
            payload["format"] = "json"
        # httpx applies the timeout to the response body. urllib can return
        # headers and then block forever while a local model is still computing.
        import httpx

        response = httpx.post(root + "/api/chat", json=payload, timeout=settings.ollama_timeout_seconds)
        response.raise_for_status()
        body = response.json()
        message = body.get("message") or {}
        return LLMResponse(
            message.get("content") or "",
            self.name,
            body.get("model") or self.model,
            int(body.get("prompt_eval_count") or 0),
            int(body.get("eval_count") or 0),
            cost_usd=0.0,
        )


class NullProvider(LLMProvider):
    """No key configured. Escalation degrades to deterministic-only rather than
    crashing the pipeline -- coverage still completes, confidence is just lower
    and more regions land in the human review queue."""

    name = "none"
    model = "none"

    async def complete(self, *, system, prompt, images=None, max_tokens=4096) -> LLMResponse:
        return LLMResponse("", "none", "none", data=None)


def _local_ollama(url: str) -> bool:
    host = (url or "").lower()
    return "127.0.0.1" in host or "localhost" in host or "[::1]" in host or "::1" in host


def _nonempty_images(images: list[bytes] | None) -> list[bytes]:
    """Drop blank crops before they hit Ollama (empty `images` -> 400 Bad Request)."""
    return [img for img in (images or []) if img]


def _image_media_type(img_bytes: bytes) -> str:
    """Infer an image MIME type from raw bytes.

    The OCR path may hand providers JPEG bytes even though the code previously
    always declared them as PNG. Vision models treat that as a malformed payload
    and can ignore or reject the image, so we need the actual detected type.
    """
    if not img_bytes:
        return "image/png"
    if img_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if img_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if img_bytes.startswith(b"GIF87a") or img_bytes.startswith(b"GIF89a"):
        return "image/gif"
    if img_bytes.startswith(b"RIFF") and img_bytes[8:12] == b"WEBP":
        return "image/webp"
    if img_bytes.startswith(b"BM"):
        return "image/bmp"
    if img_bytes.startswith(b"II*\x00") or img_bytes.startswith(b"MM\x00*"):
        return "image/tiff"
    return "image/png"


def _close_truncated(s: str) -> str:
    """Best-effort close of a JSON object cut off mid-output (budget truncation):
    terminate an open string, drop a dangling ``,``/``:``, and balance brackets."""
    in_str = esc = False
    stack: list[str] = []
    for ch in s:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if stack:
                stack.pop()
    out = s
    if in_str:
        out += '"'
    out = re.sub(r"[,:]\s*$", "", out.rstrip())
    for ch in reversed(stack):
        out += "}" if ch == "{" else "]"
    return out


def _coerce_json(text: str) -> dict | None:
    """Salvage a JSON object from a model response.

    Handles: bare JSON, ```json fences, JSON with leading/trailing prose,
    reasoning-model ``<think>…</think>`` scaffolding, trailing commas, braces that
    appear inside the reasoning text (scans every ``{`` start), and a JSON object
    truncated mid-output by the token budget (best-effort close).
    Returns None only when there is genuinely no recoverable object.
    """
    if not text:
        return None
    t = text.strip()
    # Drop reasoning-model scaffolding so a '{' inside the thinking can't mislead us.
    t = re.sub(r"(?is)<think>.*?</think>", " ", t)
    if "</think>" in t:                       # unmatched open … close pair
        t = t.rsplit("</think>", 1)[-1]
    t = re.sub(r"(?is)<think>.*$", "", t).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()

    def _try(s: str) -> dict | None:
        for cand in (s, re.sub(r",(\s*[}\]])", r"\1", s)):  # also tolerate trailing commas
            try:
                v = json.loads(cand)
            except json.JSONDecodeError:
                continue
            if isinstance(v, dict):
                return v
        return None

    whole = _try(t)
    if whole:
        return whole

    # Scan every balanced {...} span; keep the richest dict that parses. A final
    # unbalanced span (truncated output) is closed best-effort before parsing.
    best: dict | None = None
    i, n = 0, len(t)
    while True:
        start = t.find("{", i)
        if start == -1:
            break
        depth = 0
        in_str = esc = False
        end = -1
        for j in range(start, n):
            ch = t[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end != -1:
            cand = _try(t[start : end + 1])
            i = end + 1
        else:
            cand = _try(_close_truncated(t[start:]))   # truncated tail
            i = n
        if cand and (best is None or len(cand) > len(best)):
            best = cand
    return best


class LLMGateway:
    """Per-document facade: enforces the call budget and parses JSON."""

    def __init__(self, provider: LLMProvider, budget: int):
        self.provider = provider
        self.budget = budget
        self.calls = 0
        self.total_cost = 0.0
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return self.provider.name != "none" and self.calls < self.budget

    async def json(
        self, *, system: str, prompt: str, images: list[bytes] | None = None, max_tokens: int = 4096
    ) -> LLMResponse:
        """Call the model and parse a JSON object out of the reply.

        Returns a response with `.data is None` when unavailable, over budget, or
        unparseable -- callers treat that as "escalation did not help" and fall
        back to the deterministic result. Escalation must never raise.
        """
        if not self.available:
            return LLMResponse("", self.provider.name, self.provider.model)

        # Free cloud tiers intermittently return an empty body, garbled JSON, or a
        # transient 503 (e.g. NVIDIA "content safety screening unavailable"). A couple
        # of retries turn most of those into a clean read instead of a deterministic
        # fallback. A genuinely bad read still returns data=None -> caller falls back.
        attempts = 3
        last = LLMResponse("", self.provider.name, self.provider.model)
        for attempt in range(1, attempts + 1):
            async with self._lock:
                if self.calls >= self.budget:
                    break
                self.calls += 1
            try:
                r = await self.provider.complete(
                    system=system, prompt=prompt, images=images,
                    max_tokens=max_tokens, json_object=True,
                )
            except Exception as e:
                log.warning("LLM call failed (%s), attempt %d/%d: %s",
                            self.provider.name, attempt, attempts, e)
                last = LLMResponse("", self.provider.name, self.provider.model)
                await asyncio.sleep(1.2 * attempt)
                continue
            self.total_cost += r.cost_usd
            r.data = _coerce_json(r.text)
            if r.data:                       # non-empty object -> success
                return r
            last = r
            log.warning("LLM JSON empty/unparseable (%d chars), attempt %d/%d",
                        len(r.text or ""), attempt, attempts)
            await asyncio.sleep(1.0 * attempt)
        if last.data is None and last.text:
            log.warning("LLM returned unparseable JSON (%d chars) after %d attempts",
                        len(last.text), attempts)
        return last


def build_provider() -> LLMProvider:
    """Pick a provider from config.

    `auto` order: Ollama (if a local server is up) -> Claude -> OpenAI -> none.
    Local is preferred first because it is free and keeps documents on-premise;
    the cloud providers are the quality/speed upgrade, not the default.
    """
    p = settings.llm_provider
    ak, ok = settings.anthropic_api_key, settings.openai_api_key

    if p == "ollama":
        return OllamaProvider(
            settings.ollama_model, settings.ollama_base_url, settings.ollama_api_key
        )

    if p == "anthropic":
        if not ak:
            log.warning("llm_provider=anthropic but ANTHROPIC_API_KEY is unset")
            return NullProvider()
        return AnthropicProvider(ak, settings.anthropic_model)

    if p == "openai":
        if not ok:
            log.warning("llm_provider=openai but OPENAI_API_KEY is unset")
            return NullProvider()
        return OpenAIProvider(ok, settings.openai_model)

    if p == "auto":
        if _ollama_ready():
            log.info("auto: using local Ollama (%s)", settings.ollama_model)
            return OllamaProvider(
            settings.ollama_model, settings.ollama_base_url, settings.ollama_api_key
        )
        if ak:
            return AnthropicProvider(ak, settings.anthropic_model)
        if ok:
            return OpenAIProvider(ok, settings.openai_model)
        log.warning("No LLM available; running deterministic-only (more regions land in review).")

    return NullProvider()


def exact_identifier_installed(want: str, names: set[str]) -> bool:
    """True only when the configured tag is present. Prefix matches do not count."""
    return bool(want) and want in names


def _ollama_ready() -> bool:
    """Is Ollama actually able to serve the configured model right now?

    Checked up front rather than on first use: discovering the model was never
    pulled halfway through a 400-page document is an expensive way to find out.
    """
    import httpx

    base = settings.ollama_base_url.rstrip("/")

    # Cloud: models are hosted, so there is nothing to "pull". A key is the only
    # precondition, and /v1/models is the authenticated way to confirm it.
    if "ollama.com" in base:
        if not settings.ollama_api_key:
            log.warning("Ollama Cloud selected but OLLAMA_API_KEY is unset")
            return False
        try:
            r = httpx.get(
                f"{base}/v1/models",
                headers={"Authorization": f"Bearer {settings.ollama_api_key}"},
                timeout=8.0,
            )
            r.raise_for_status()
            ids = {m.get("id", "") for m in r.json().get("data", [])}
        except Exception as e:
            log.warning("Ollama Cloud unreachable: %s", e)
            return False
        if settings.ollama_model in ids:
            return True
        log.warning("Ollama Cloud has no model '%s'", settings.ollama_model)
        return False

    try:
        r = httpx.get(f"{base}/api/tags", timeout=2.0)
        r.raise_for_status()
        names = {m.get("name", "") for m in r.json().get("models", [])}
    except Exception:
        return False

    if not names:
        log.warning("Ollama is running but has no models pulled: `ollama pull %s`",
                    settings.ollama_model)
        return False

    want = settings.ollama_model
    # The configured identifier must be installed exactly. A shared name prefix,
    # such as gemma4:latest standing in for gemma4:31b, is not availability.
    if exact_identifier_installed(want, names):
        return True
    log.warning("Ollama model '%s' not pulled (have: %s)", want, ", ".join(sorted(names)))
    return False


def gateway() -> LLMGateway:
    return LLMGateway(build_provider(), settings.llm_max_calls_per_document)
