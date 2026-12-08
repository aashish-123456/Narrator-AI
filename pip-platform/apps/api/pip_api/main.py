"""Protocol Intelligence Platform -- API entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .adapters.llm import build_provider
from .adapters.queue import queue
from .api.routers import admin, auth, documents, review, ws
from .config import get_settings
from .db.base import init_db
from .services.bootstrap import bootstrap_org

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)-24s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("pip")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    admin_email, created = bootstrap_org()

    provider = build_provider()
    log.info("─" * 72)
    log.info("%s (%s)", settings.app_name, settings.environment)
    log.info("  database : %s", settings.database_url.split("://")[0])
    log.info("  storage  : %s", settings.storage_backend)
    log.info("  queue    : %s", settings.queue_backend)
    log.info("  events   : %s", settings.event_backend)
    log.info("  llm      : %s (%s)", provider.name, provider.model)
    if provider.name == "none":
        log.warning(
            "  no LLM key set -> diagrams and scanned pages cannot be interpreted; "
            "set ANTHROPIC_API_KEY or OPENAI_API_KEY in .env"
        )
    if created:
        log.info("  bootstrap admin: %s / %s", admin_email, settings.bootstrap_admin_password)
    log.info("  docs     : http://localhost:8000/docs")
    log.info("─" * 72)
    yield


app = FastAPI(
    title="Protocol Intelligence Platform",
    description="Agentic multimodal PDF extraction with 100% coverage guarantees.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth.router, documents.router, review.router, admin.router):
    app.include_router(r, prefix=settings.api_prefix)
app.include_router(ws.router)  # WS is not under the versioned REST prefix


@app.get("/health", tags=["health"])
def health():
    return {
        "status": "ok",
        "environment": settings.environment,
        "queue_depth": queue().depth(),
        "llm_provider": build_provider().name,
    }
