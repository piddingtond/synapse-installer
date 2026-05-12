"""
Helix API — main.py
FastAPI application entry point.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routers import chat, agent, vault, files, health, ws, memory, telegram, ases
from api.core.config import get_settings
from api.core.redis_client import get_redis
from api.core.megamem_client import close_driver, _get_driver
from api.core.memboot import seed_identity_if_empty

# ─── Logging ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, get_settings().LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("helix")


# ─── Lifespan ────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Helix API starting up…")

    # Redis (optional — degrades gracefully)
    try:
        r = await get_redis()
        await r.ping()
        logger.info("Redis connected.")
    except Exception as exc:
        logger.warning("Redis not available at startup: %s", exc)

    # Neo4j MegaMem (optional — degrades gracefully)
    try:
        driver = await _get_driver()
        if driver:
            logger.info("Neo4j MegaMem connected.")
            # Seed baseline identity/user nodes if the graph is empty
            await seed_identity_if_empty()
        else:
            logger.warning("Neo4j MegaMem not available — memory features disabled.")
    except Exception as exc:
        logger.warning("Neo4j startup check failed: %s", exc)

    yield

    # Shutdown
    logger.info("Helix API shutting down.")
    await close_driver()


# ─── App ────────────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Helix API",
    version="3.0.0",
    description="Local-first Claude AI assistant with streaming, agent runner, and vault tools.",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ─── CORS ─────────────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Routers ────────────────────────────────────────────────────────────────────────────

app.include_router(health.router,   tags=["health"])
app.include_router(chat.router,     prefix="/chat",     tags=["chat"])
app.include_router(agent.router,    prefix="/agent",    tags=["agent"])
app.include_router(vault.router,    prefix="/vault",    tags=["vault"])
app.include_router(files.router,    prefix="/files",    tags=["files"])
app.include_router(ws.router,       tags=["websocket"])
app.include_router(memory.router,   prefix="/memory",   tags=["memory"])
app.include_router(telegram.router, prefix="/telegram", tags=["telegram"])
app.include_router(ases.router,     prefix="/ases",     tags=["ases"])


# ─── Global exception handler ───────────────────────────────────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_server_error", "detail": str(exc)},
    )
