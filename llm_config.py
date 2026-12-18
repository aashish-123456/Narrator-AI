"""Central LLM/embedding provider for the healthcare chatbot.

Why this file exists: the chatbot constructed `ChatOpenAI()` and
`OpenAIEmbeddings()` in six different places. Pointing those at a new provider
meant editing six call sites and getting all six right. Now there is one place
that owns provider config, and the call sites just ask for a model.

The split, and the reason for it:

  CHAT       -> Ollama Cloud (https://ollama.com/v1)
                OpenAI-compatible, so LangChain's ChatOpenAI drives it directly
                with nothing but a different base_url.

  EMBEDDINGS -> LOCAL Ollama (http://localhost:11434)
                Not a preference -- a constraint. Ollama Cloud does not serve an
                embeddings endpoint at all (/v1/embeddings returns 404), so the
                FAISS knowledge base has to get its vectors somewhere else.
                Running them locally also means patient text in an uploaded PDF
                is never sent anywhere to be embedded, which is the right default
                for healthcare data regardless.

  SPEECH     -> unavailable. Ollama has no speech-to-text of any kind. See
                transcribe_audio() below; the Whisper call sites cannot migrate.
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# --- Ollama Cloud (chat) ---------------------------------------------------
OLLAMA_CLOUD_URL = "https://ollama.com/v1"
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY")

# Google's Gemma 3. Chosen over gpt-oss:120b because gpt-oss is a *reasoning*
# model: it spends tokens in a hidden `reasoning` field and returns an empty
# `content` if max_tokens is small -- which fails silently and looks like a bug
# in your code rather than a token budget problem.
CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "gemma3:12b")

# --- Local Ollama (embeddings) ---------------------------------------------
OLLAMA_LOCAL_URL = os.getenv("OLLAMA_LOCAL_URL", "http://localhost:11434")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")


class ProviderNotConfigured(RuntimeError):
    """Raised with an actionable message instead of a 401 from deep inside LangChain."""


def get_chat_llm(temperature: float = 0.7, max_tokens: int = 2048, **kwargs):
    """Chat model, served by Ollama Cloud.

    `max_tokens` defaults high deliberately: several Ollama Cloud models are
    reasoning models that consume the budget before emitting any visible text.
    """
    from langchain_openai import ChatOpenAI

    if not OLLAMA_API_KEY:
        raise ProviderNotConfigured(
            "OLLAMA_API_KEY is not set. Add it to your .env file:\n"
            "    OLLAMA_API_KEY=your_key_here\n"
            "Get one at https://ollama.com/settings/keys"
        )

    return ChatOpenAI(
        model=CHAT_MODEL,
        base_url=OLLAMA_CLOUD_URL,
        api_key=OLLAMA_API_KEY,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs,
    )


def get_embeddings():
    """Embeddings, served by the LOCAL Ollama daemon.

    Fails loudly with a fix-it message rather than letting FAISS blow up with an
    opaque connection error three frames deep.
    """
    from langchain_ollama import OllamaEmbeddings

    if not _local_ollama_ready():
        raise ProviderNotConfigured(
            f"Local Ollama is not serving '{EMBED_MODEL}' at {OLLAMA_LOCAL_URL}.\n"
            "Embeddings cannot use Ollama Cloud -- it has no /v1/embeddings endpoint.\n"
            "Fix:\n"
            "    1. make sure the Ollama app is running\n"
            f"    2. ollama pull {EMBED_MODEL}"
        )

    return OllamaEmbeddings(model=EMBED_MODEL, base_url=OLLAMA_LOCAL_URL)


def _local_ollama_ready() -> bool:
    """Is the local daemon up AND serving the embedding model?

    Checked up front, because discovering it halfway through embedding a 200-page
    PDF wastes several minutes of the user's time for no reason.
    """
    import httpx

    try:
        r = httpx.get(f"{OLLAMA_LOCAL_URL}/api/tags", timeout=3.0)
        r.raise_for_status()
        names = {m.get("name", "") for m in r.json().get("models", [])}
    except Exception:
        return False
    # Ollama reports "name:tag"; tolerate the tag being omitted in config.
    return any(n.split(":")[0] == EMBED_MODEL.split(":")[0] for n in names)


def transcribe_audio(*_args, **_kwargs):
    """Audio transcription is NOT available through Ollama.

    Ollama serves no speech-to-text model of any kind, so the three `whisper-1`
    call sites in healthcare_chatbot1.py have no Ollama equivalent. They need a
    funded OpenAI key, or a local Whisper (`pip install openai-whisper`), or the
    voice feature has to be turned off. Raising here is deliberate: silently
    returning "" would make the voice feature look broken rather than unbuilt.
    """
    raise ProviderNotConfigured(
        "Speech-to-text is not available on Ollama (no Whisper equivalent).\n"
        "Options: (a) fund an OpenAI key and keep whisper-1, "
        "(b) pip install openai-whisper and run it locally, "
        "(c) disable the voice input feature."
    )


def provider_status() -> dict:
    """Health summary, so the app can show what actually works before a user tries it."""
    return {
        "chat": {
            "provider": "Ollama Cloud",
            "model": CHAT_MODEL,
            "configured": bool(OLLAMA_API_KEY),
        },
        "embeddings": {
            "provider": "Ollama (local)",
            "model": EMBED_MODEL,
            "configured": _local_ollama_ready(),
        },
        "speech_to_text": {"provider": "none", "configured": False},
    }
