"""
Helix API — routers/health.py
Health, readiness, status, and model-catalogue endpoints.

GET  /health      Liveness probe — always returns 200 if the process is up
GET  /ready       Readiness probe — checks Redis + vault + API keys
GET  /status      Extended status: active model, paths, settings summary
GET  /models      Full catalogue of all supported models (all providers)
POST /restart     Graceful process restart (Docker-friendly)
"""

from __future__ import annotations
import logging
import os
import sys
from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.core.config import get_settings, AVAILABLE_MODELS, DEFAULT_MODEL
from api.core.redis_client import get_redis
from api.core.megamem_client import get_megamem

logger = logging.getLogger("helix.health")
router = APIRouter()


# ─── GET /health ──────────────────────────────────────────────────────────────

@router.get("/health", tags=["health"])
async def health():
    """Liveness probe. Returns 200 as long as the process is running."""
    s = get_settings()
    return {
        "status":  "ok",
        "service": "Helix API",
        "version": "3.0.0",
        "model":   s.ANTHROPIC_MODEL,
    }


# ─── GET /ready ───────────────────────────────────────────────────────────────

@router.get("/ready", tags=["health"])
async def readiness():
    """Readiness probe. Checks Redis, vault, and Anthropic API key."""
    s = get_settings()
    checks: dict = {}

    # Redis
    try:
        r = await get_redis()
        await r.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # Vault directory
    vault = Path(s.vault_path_abs)
    checks["vault"] = "ok" if vault.exists() else f"missing: {vault}"

    # Anthropic API key
    checks["anthropic_key"] = (
        "ok" if s.ANTHROPIC_API_KEY.startswith("sk-") else "missing or invalid"
    )

    # Active model in catalogue
    checks["model"] = (
        "ok" if s.ANTHROPIC_MODEL in AVAILABLE_MODELS
        else f"custom model: {s.ANTHROPIC_MODEL}"
    )

    # Neo4j MegaMem
    try:
        mem = await get_megamem()
        if mem:
            total = await mem.count()
            checks["neo4j"] = f"ok ({total} memory nodes)"
        else:
            checks["neo4j"] = "unavailable (degraded -- memory features disabled)"
    except Exception as e:
        checks["neo4j"] = f"error: {e}"

    # Telegram bot
    tg_token = getattr(s, "TELEGRAM_BOT_TOKEN", "")
    checks["telegram"] = "ok" if tg_token else "not configured"

    all_ok = all(
        v == "ok" or v.startswith("ok") or "custom model" in v or "not configured" in v
        for v in checks.values()
    )
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ready" if all_ok else "degraded", "checks": checks},
    )


# ─── GET /status ──────────────────────────────────────────────────────────────

@router.get("/status", tags=["health"])
async def status():
    """Extended status: active model, provider keys configured, paths."""
    s = get_settings()

    # Which provider keys are configured?
    providers_ready = {
        "anthropic":  bool(s.ANTHROPIC_API_KEY.startswith("sk-")),
        "openai":     bool(s.OPENAI_API_KEY),
        "google":     bool(s.GOOGLE_API_KEY),
        "mistral":    bool(s.MISTRAL_API_KEY),
        "groq":       bool(s.GROQ_API_KEY),
        "xai":        bool(s.XAI_API_KEY),
        "cohere":     bool(s.COHERE_API_KEY),
        "together_ai":bool(s.TOGETHER_API_KEY),
        "ollama":     True,  # local — always potentially available
        "lm_studio":  True,  # local — always potentially available
    }

    # Memory stats
    memory_info: dict = {"neo4j": "unavailable"}
    try:
        mem = await get_megamem()
        if mem:
            total = await mem.count()
            memory_info = {
                "neo4j":       "connected",
                "total_nodes": total,
                "neo4j_uri":   s.NEO4J_URI,
                "graph_ui":    "http://127.0.0.1:8899/memory-graph.html",
                "mem_palace_threshold": s.MEM_PALACE_THRESHOLD,
                "mem_palace_keep":      s.MEM_PALACE_KEEP,
            }
    except Exception:
        pass

    return {
        "status":           "ok",
        "version":          "3.0.0",
        "model":            s.ANTHROPIC_MODEL,
        "model_info":       s.active_model_info,
        "providers_ready":  providers_ready,
        "memory":           memory_info,
        "telegram":         "configured" if getattr(s, "TELEGRAM_BOT_TOKEN", "") else "not configured",
        "vault_path":       s.VAULT_PATH,
        "watch_path":       s.WATCH_PATH,
        "upload_path":      s.UPLOAD_PATH,
        "ollama_base_url":  s.OLLAMA_BASE_URL,
        "lmstudio_base_url":s.LMSTUDIO_BASE_URL,
        "log_level":        s.LOG_LEVEL,
        "max_tokens":       s.ANTHROPIC_MAX_TOKENS,
        "agent": {
            "max_iterations":  s.AGENT_MAX_ITERATIONS,
            "timeout_seconds": s.AGENT_TIMEOUT_SECONDS,
        },
        "services": {
            "helix": "http://127.0.0.1:3737",
            "neo4j_http":   "http://127.0.0.1:7474",
            "neo4j_bolt":   "bolt://127.0.0.1:7687",
            "memory_graph": "http://127.0.0.1:8899/memory-graph.html",
            "openclaw":     "http://127.0.0.1:18789",
        },
    }


# ─── GET /models ──────────────────────────────────────────────────────────────

@router.get("/models", tags=["models"])
async def list_models():
    """
    Full catalogue of all supported models, grouped by provider.

    Providers:
      anthropic    Claude models (Opus, Sonnet, Haiku)
      openai       GPT-4o, o3, o4-mini, GPT-4 Turbo
      google       Gemini 2.5 Pro, 2.0 Flash, 1.5 Pro/Flash
      mistral      Mistral Large, Small, Codestral
      groq         Llama, Gemma, Mixtral via Groq LPU (ultra-fast)
      xai          Grok 3 / Grok 3 Mini
      cohere       Command R+ / Command R
      together_ai  Meta Llama, vision models
      ollama       Any locally-downloaded model via Ollama
      lm_studio    Any locally-loaded model via LM Studio

    Availability:
      cloud models require the corresponding API key in .env
      local models (ollama, lm_studio) require the server running locally

    How to switch:
      1. Set ANTHROPIC_MODEL=<id> in .env for the default model.
      2. Pass "model": "<id>" in any /chat or /agent request to override per-request.

    Tiers:
      premium  — Most capable, higher cost
      standard — Balanced speed + intelligence (recommended)
      fast     — Fastest, lowest cost
      local    — Runs on your own hardware (no API key needed)
    """
    s = get_settings()

    # Determine which providers have keys configured
    key_status = {
        "anthropic":  s.ANTHROPIC_API_KEY.startswith("sk-"),
        "openai":     bool(s.OPENAI_API_KEY),
        "google":     bool(s.GOOGLE_API_KEY),
        "mistral":    bool(s.MISTRAL_API_KEY),
        "groq":       bool(s.GROQ_API_KEY),
        "xai":        bool(s.XAI_API_KEY),
        "cohere":     bool(s.COHERE_API_KEY),
        "together_ai":bool(s.TOGETHER_API_KEY),
            "fireworks_ai": bool(s.FIREWORKS_API_KEY),
        "ollama":       True,   # local
        "lm_studio":    True,   # local
    }

    # Build flat list + group by provider
    models = []
    by_provider: dict = defaultdict(list)

    for model_id, info in AVAILABLE_MODELS.items():
        provider = info.get("provider", "unknown")
        entry = {
            "id":          model_id,
            "active":      model_id == s.ANTHROPIC_MODEL,
            "recommended": info.get("recommended") == "true",
            "available":   key_status.get(provider, False),
            **info,
        }
        models.append(entry)
        by_provider[provider].append(entry)

    return {
        "active_model":  s.ANTHROPIC_MODEL,
        "default_model": DEFAULT_MODEL,
        "total":         len(models),
        "models":        models,
        "by_provider":   dict(by_provider),
        "provider_status": key_status,
        "local_endpoints": {
            "ollama":    s.OLLAMA_BASE_URL,
            "lm_studio": s.LMSTUDIO_BASE_URL,
        },
        "how_to_switch": (
            "Set ANTHROPIC_MODEL=<id> in your .env and restart, or pass "
            "'model: <id>' in any /chat or /agent request body."
        ),
    }


# ─── POST /restart ────────────────────────────────────────────────────

@router.post("/restart", tags=["health"])
async def restart():
    """Graceful restart: re-exec the current Python process."""
    logger.warning("Restart requested via API.")
    import os, sys
    os.execv(sys.executable, [sys.executable] + sys.argv)
