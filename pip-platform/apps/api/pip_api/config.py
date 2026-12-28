"""Runtime configuration.

Every enterprise dependency (Postgres, Redis, Celery, S3) is selected by an env
var and resolved through an adapter factory. Local mode is the default so the
platform boots with zero infrastructure; production flips the same switches
without touching application code.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]  # .../pip-platform


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- app ----
    app_name: str = "Protocol Intelligence Platform"
    environment: Literal["local", "staging", "production"] = "local"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"

    # ---- security ----
    # Rotate in production. RBAC + API keys + audit trail all key off this.
    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_ttl_minutes: int = 60          # M5: was 12 h; short-lived tokens limit replay of a leaked token
    bootstrap_admin_email: str = "admin@pip.local"
    bootstrap_admin_password: str = "ChangeMe!123"

    # ---- persistence ----
    # local  -> sqlite (zero setup)
    # prod   -> postgresql+psycopg://user:pass@host/db   (pgvector auto-enabled)
    database_url: str = f"sqlite:///{(ROOT / 'var' / 'pip.db').as_posix()}"

    # ---- object storage ----
    storage_backend: Literal["local", "s3"] = "local"
    storage_root: Path = ROOT / "var" / "objects"
    s3_bucket: str = "pip-artifacts"
    s3_endpoint_url: str | None = None  # set for MinIO
    aws_region: str = "us-east-1"

    # ---- job queue ----
    # inprocess -> asyncio background tasks (single node, no broker)
    # celery    -> distributed workers (needs redis/rabbitmq broker_url)
    queue_backend: Literal["inprocess", "celery"] = "inprocess"
    broker_url: str = "redis://localhost:6379/0"
    max_concurrent_documents: int = 2

    # ---- event bus (drives the live WebSocket highlighting) ----
    # memory -> single-process pub/sub
    # redis  -> cross-worker fan-out, required when queue_backend=celery
    event_backend: Literal["memory", "redis"] = "memory"
    redis_url: str = "redis://localhost:6379/1"

    # ---- LLM (provider-pluggable; escalation path only) ----
    # auto -> local Ollama if it is serving the model, else Claude, else OpenAI.
    llm_provider: Literal["auto", "ollama", "anthropic", "openai", "huggingface", "none"] = "auto"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    anthropic_model: str = "claude-opus-4-8"
    openai_model: str = "gpt-4o"
    # Ollama runs in two modes and the difference matters:
    #   local : http://localhost:11434, no key, free, documents never leave the box
    #   cloud : https://ollama.com,     needs OLLAMA_API_KEY, far faster
    # Both speak the same OpenAI-compatible /v1 API, so only these two vars change.
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2-vision:11b"
    ollama_api_key: str | None = None
    llm_max_calls_per_document: int = 120  # hard cost ceiling per doc
    llm_timeout_seconds: int = 90
    # Local vision inference on CPU is minutes-per-image, not seconds. A 90s
    # timeout would fail every escalation and silently look like "the model is
    # bad" rather than "we hung up on it".
    ollama_timeout_seconds: int = 600
    # How long Ollama keeps the model resident between calls. Default "-1" = keep loaded
    # indefinitely, so a build of ~120 serial calls never pays the (tens of seconds to
    # minutes, for a 18-20 GB 31B model) reload tax between calls. Override via OLLAMA_KEEP_ALIVE
    # (e.g. "30m", or "0" to unload immediately). Only applied on the local /api/chat path.
    ollama_keep_alive: str = "-1"
    # Context window for a LOCAL vision call. The image + prompt rarely need 8192 tokens, and on
    # CPU the prompt-eval cost scales with this, so lowering it (e.g. 4096-6144) speeds up each
    # hard-table/figure read with little accuracy loss on normal clinical tables. Override via
    # OLLAMA_IMAGE_NUM_CTX. Kept at 8192 by default (no behaviour change).
    ollama_image_num_ctx: int = 8192
    # Hugging Face local Gemma 4 (transformers + torch + accelerate). Gated — set HF_TOKEN.
    hf_gemma_model: str = "google/gemma-4-31B-it"
    hf_gemma_max_new_tokens: int = 2048

    # ---- extraction thresholds (drive escalation + review routing) ----
    ocr_confidence_floor: float = 88.0
    table_confidence_floor: float = 85.0
    coverage_target: float = 100.0
    review_confidence_floor: float = 80.0
    raster_dpi: int = 150

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgres")


_INSECURE_JWT_SECRETS = {"dev-only-insecure-secret-change-me", "", "changeme", "secret"}
_INSECURE_ADMIN_PASSWORDS = {"ChangeMe!123", "", "admin", "password"}


class InsecureConfigError(RuntimeError):
    """Raised at startup when a non-local deployment still uses a default credential."""


def _assert_secure(s: "Settings") -> None:
    """Outside local mode, never run with the PUBLIC default JWT signing secret or bootstrap owner
    password (anyone could mint an OWNER token or log in as owner) -- security review C2.

    No extra setup is required: when JWT_SECRET / BOOTSTRAP_ADMIN_PASSWORD are not set (or are the
    default / too short), a strong random value is generated for this process instead. Tokens then
    stop working after a restart, and the bootstrap owner password is unknown to everyone (the
    Streamlit UI does not use API logins). Set both explicitly to keep them stable. Values are never
    logged. Set API_STRICT_SECRETS=1 to refuse to start instead."""
    if s.environment == "local":
        return
    import logging
    import os
    import secrets as _secrets
    log = logging.getLogger("pip.config")
    strict = os.environ.get("API_STRICT_SECRETS", "").strip().lower() in ("1", "true", "yes", "on")
    problems = []
    if s.jwt_secret in _INSECURE_JWT_SECRETS or len(s.jwt_secret) < 32:
        problems.append("JWT_SECRET")
        if not strict:
            s.jwt_secret = _secrets.token_urlsafe(48)
    if s.bootstrap_admin_password in _INSECURE_ADMIN_PASSWORDS or len(s.bootstrap_admin_password) < 12:
        problems.append("BOOTSTRAP_ADMIN_PASSWORD")
        if not strict:
            s.bootstrap_admin_password = _secrets.token_urlsafe(24)
    if problems and strict:
        raise InsecureConfigError(
            f"Refusing to start in ENVIRONMENT={s.environment}: {', '.join(problems)} "
            "is the default or too short")
    if problems:
        log.warning("%s not set (or default) -- using a random per-process value", " and ".join(problems))


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    _assert_secure(s)
    (ROOT / "var").mkdir(parents=True, exist_ok=True)
    if s.storage_backend == "local":
        s.storage_root.mkdir(parents=True, exist_ok=True)
    return s
