"""
Helix API — core/config.py
All configuration loaded from environment variables.

MODEL QUICK REFERENCE
─────────────────────
Set ANTHROPIC_MODEL (or pass model per-request) to choose any supported model.

ANTHROPIC (Claude)
  claude-opus-4-6              Most capable. Best for complex reasoning.
  claude-sonnet-4-6            Recommended default. Fast + smart.
  claude-haiku-4-5-20251001    Fastest & cheapest Claude.

OPENAI
  openai/gpt-4o                Best OpenAI all-rounder.
  openai/gpt-4o-mini           Fast + affordable OpenAI.
  openai/o3                    OpenAI reasoning model.
  openai/o4-mini               Fast OpenAI reasoning.

GOOGLE
  gemini/gemini-2.5-pro-preview-03-25   Most capable Gemini.
  gemini/gemini-2.0-flash               Fast Gemini.
  gemini/gemini-1.5-pro                 Previous-gen Gemini Pro.

MISTRAL
  mistral/mistral-large-latest     Mistral flagship.
  mistral/mistral-small-latest     Fast Mistral.
  mistral/codestral-latest         Mistral code specialist.

GROQ (ultra-fast cloud inference)
  groq/llama-3.3-70b-versatile    Llama 3.3 70B via Groq.
  groq/llama3-8b-8192             Llama 3 8B via Groq.
  groq/gemma2-9b-it               Gemma 2 9B via Groq.
  groq/mixtral-8x7b-32768         Mixtral via Groq.

xAI
  xai/grok-3                  Grok 3 flagship.
  xai/grok-3-mini             Grok 3 mini.

COHERE
  cohere/command-r-plus-08-2024   Command R+ (retrieval-optimised).
  cohere/command-r-08-2024        Command R.

TOGETHER AI
  together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo
  together_ai/meta-llama/Llama-3.2-90B-Vision-Instruct-Turbo

OLLAMA (local — set OLLAMA_BASE_URL, default http://localhost:11434)
  ollama/llama3.2              Llama 3.2 3B
  ollama/llama3.2:1b           Llama 3.2 1B (tiny)
  ollama/mistral               Mistral 7B
  ollama/qwen2.5               Qwen 2.5 7B
  ollama/qwen2.5-coder         Qwen 2.5 Coder
  ollama/phi4                  Microsoft Phi-4
  ollama/deepseek-r1           DeepSeek R1 (reasoning)
  ollama/codellama             Code Llama
  ollama/gemma2                Gemma 2 9B

LM STUDIO (local OpenAI-compatible — set LMSTUDIO_BASE_URL, default http://localhost:1234/v1)
  lm_studio/local              Any model loaded in LM Studio

All cloud models support streaming, tool use, and vision (where available).
Local models require the corresponding server running on your machine.
"""

from __future__ import annotations
import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from pydantic_settings import BaseSettings, SettingsConfigDict


# ─── Model catalogue ──────────────────────────────────────────────────────────

AVAILABLE_MODELS: Dict[str, Dict] = {

    # ── Anthropic (Claude) ────────────────────────────────────────────────────
    "claude-opus-4-6": {
        "name": "Claude Opus 4.6", "provider": "anthropic",
        "description": "Most capable model. Best for complex reasoning, analysis, and long documents.",
        "tier": "premium", "context": "200k tokens",
    },
    "claude-sonnet-4-6": {
        "name": "Claude Sonnet 4.6", "provider": "anthropic",
        "description": "Best balance of speed and intelligence. Recommended for most use cases.",
        "tier": "standard", "context": "200k tokens", "recommended": "true",
    },
    "claude-haiku-4-5-20251001": {
        "name": "Claude Haiku 4.5", "provider": "anthropic",
        "description": "Fastest and most affordable Claude. Great for simple tasks.",
        "tier": "fast", "context": "200k tokens",
    },
    "claude-3-5-sonnet-20241022": {
        "name": "Claude 3.5 Sonnet", "provider": "anthropic",
        "description": "Previous-generation Sonnet. Solid all-rounder.",
        "tier": "standard", "context": "200k tokens",
    },
    "claude-3-5-haiku-20241022": {
        "name": "Claude 3.5 Haiku", "provider": "anthropic",
        "description": "Previous-generation Haiku. Fast and affordable.",
        "tier": "fast", "context": "200k tokens",
    },
    "claude-3-opus-20240229": {
        "name": "Claude 3 Opus", "provider": "anthropic",
        "description": "Previous-generation Opus. Very capable, slower.",
        "tier": "premium", "context": "200k tokens",
    },

    # ── OpenAI ────────────────────────────────────────────────────────────────
    "openai/gpt-4o": {
        "name": "GPT-4o", "provider": "openai",
        "description": "OpenAI flagship. Fast, smart, multimodal.",
        "tier": "standard", "context": "128k tokens",
    },
    "openai/gpt-4o-mini": {
        "name": "GPT-4o Mini", "provider": "openai",
        "description": "Fast and affordable GPT-4o variant.",
        "tier": "fast", "context": "128k tokens",
    },
    "openai/o3": {
        "name": "o3", "provider": "openai",
        "description": "OpenAI advanced reasoning model.",
        "tier": "premium", "context": "200k tokens",
    },
    "openai/o4-mini": {
        "name": "o4 Mini", "provider": "openai",
        "description": "Fast OpenAI reasoning model.",
        "tier": "standard", "context": "200k tokens",
    },
    "openai/gpt-4-turbo": {
        "name": "GPT-4 Turbo", "provider": "openai",
        "description": "Previous-generation GPT-4 Turbo.",
        "tier": "standard", "context": "128k tokens",
    },

    # ── Google ────────────────────────────────────────────────────────────────
    "gemini/gemini-2.5-pro-preview-03-25": {
        "name": "Gemini 2.5 Pro", "provider": "google",
        "description": "Google's most capable model. Excellent reasoning and coding.",
        "tier": "premium", "context": "1M tokens",
    },
    "gemini/gemini-2.0-flash": {
        "name": "Gemini 2.0 Flash", "provider": "google",
        "description": "Fast Gemini 2.0 with multimodal support.",
        "tier": "fast", "context": "1M tokens",
    },
    "gemini/gemini-1.5-pro": {
        "name": "Gemini 1.5 Pro", "provider": "google",
        "description": "Previous-generation Gemini Pro. 1M context.",
        "tier": "standard", "context": "1M tokens",
    },
    "gemini/gemini-1.5-flash": {
        "name": "Gemini 1.5 Flash", "provider": "google",
        "description": "Fast previous-generation Gemini.",
        "tier": "fast", "context": "1M tokens",
    },

    # ── Mistral ───────────────────────────────────────────────────────────────
    "mistral/mistral-large-latest": {
        "name": "Mistral Large", "provider": "mistral",
        "description": "Mistral's flagship model. Strong reasoning and code.",
        "tier": "premium", "context": "128k tokens",
    },
    "mistral/mistral-small-latest": {
        "name": "Mistral Small", "provider": "mistral",
        "description": "Fast and efficient Mistral model.",
        "tier": "fast", "context": "32k tokens",
    },
    "mistral/codestral-latest": {
        "name": "Codestral", "provider": "mistral",
        "description": "Mistral's code-specialist model.",
        "tier": "standard", "context": "32k tokens",
    },

    # ── Groq (ultra-fast cloud inference) ────────────────────────────────────
    "groq/llama-3.3-70b-versatile": {
        "name": "Llama 3.3 70B (Groq)", "provider": "groq",
        "description": "Meta's Llama 3.3 70B served on Groq's LPU for ultra-low latency.",
        "tier": "standard", "context": "128k tokens",
    },
    "groq/llama3-8b-8192": {
        "name": "Llama 3 8B (Groq)", "provider": "groq",
        "description": "Llama 3 8B — very fast and free-tier friendly.",
        "tier": "fast", "context": "8k tokens",
    },
    "groq/gemma2-9b-it": {
        "name": "Gemma 2 9B (Groq)", "provider": "groq",
        "description": "Google Gemma 2 9B instruction-tuned via Groq.",
        "tier": "fast", "context": "8k tokens",
    },
    "groq/mixtral-8x7b-32768": {
        "name": "Mixtral 8x7B (Groq)", "provider": "groq",
        "description": "Mixtral MoE model served on Groq.",
        "tier": "standard", "context": "32k tokens",
    },

    # ── xAI ───────────────────────────────────────────────────────────────────
    "xai/grok-3": {
        "name": "Grok 3", "provider": "xai",
        "description": "xAI's flagship Grok 3 model.",
        "tier": "premium", "context": "131k tokens",
    },
    "xai/grok-3-mini": {
        "name": "Grok 3 Mini", "provider": "xai",
        "description": "Fast and efficient Grok 3 variant.",
        "tier": "standard", "context": "131k tokens",
    },

    # ── Cohere ────────────────────────────────────────────────────────────────
    "cohere/command-r-plus-08-2024": {
        "name": "Command R+", "provider": "cohere",
        "description": "Cohere's most capable model. Optimised for RAG and tool use.",
        "tier": "premium", "context": "128k tokens",
    },
    "cohere/command-r-08-2024": {
        "name": "Command R", "provider": "cohere",
        "description": "Cohere Command R — fast retrieval-optimised model.",
        "tier": "standard", "context": "128k tokens",
    },

    # ── Together AI ───────────────────────────────────────────────────────────
    "together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo": {
        "name": "Llama 3.3 70B Turbo (Together)", "provider": "together_ai",
        "description": "Meta Llama 3.3 70B via Together AI — fast inference.",
        "tier": "standard", "context": "128k tokens",
    },
    "together_ai/meta-llama/Llama-3.2-90B-Vision-Instruct-Turbo": {
        "name": "Llama 3.2 90B Vision (Together)", "provider": "together_ai",
        "description": "Meta Llama 3.2 90B multimodal via Together AI.",
        "tier": "premium", "context": "128k tokens",
    },

    # ── Ollama (local) ────────────────────────────────────────────────────────
    "ollama/llama3.2": {
        "name": "Llama 3.2 3B (local)", "provider": "ollama",
        "description": "Meta Llama 3.2 3B running locally via Ollama.",
        "tier": "local", "context": "128k tokens", "local": True,
    },
    "ollama/llama3.2:1b": {
        "name": "Llama 3.2 1B (local)", "provider": "ollama",
        "description": "Tiny Llama 3.2 1B — runs on almost any hardware.",
        "tier": "local", "context": "128k tokens", "local": True,
    },
    "ollama/mistral": {
        "name": "Mistral 7B (local)", "provider": "ollama",
        "description": "Mistral 7B running locally via Ollama.",
        "tier": "local", "context": "32k tokens", "local": True,
    },
    "ollama/qwen2.5": {
        "name": "Qwen 2.5 7B (local)", "provider": "ollama",
        "description": "Alibaba Qwen 2.5 running locally via Ollama.",
        "tier": "local", "context": "128k tokens", "local": True,
    },
    "ollama/qwen2.5-coder": {
        "name": "Qwen 2.5 Coder (local)", "provider": "ollama",
        "description": "Qwen 2.5 Coder — code-specialist, runs locally.",
        "tier": "local", "context": "128k tokens", "local": True,
    },
    "ollama/phi4": {
        "name": "Phi-4 (local)", "provider": "ollama",
        "description": "Microsoft Phi-4 running locally via Ollama.",
        "tier": "local", "context": "16k tokens", "local": True,
    },
    "ollama/deepseek-r1": {
        "name": "DeepSeek R1 (local)", "provider": "ollama",
        "description": "DeepSeek R1 reasoning model running locally.",
        "tier": "local", "context": "64k tokens", "local": True,
    },
    "ollama/codellama": {
        "name": "Code Llama (local)", "provider": "ollama",
        "description": "Meta Code Llama running locally via Ollama.",
        "tier": "local", "context": "16k tokens", "local": True,
    },
    "ollama/gemma2": {
        "name": "Gemma 2 9B (local)", "provider": "ollama",
        "description": "Google Gemma 2 running locally via Ollama.",
        "tier": "local", "context": "8k tokens", "local": True,
    },

    # ── LM Studio (local OpenAI-compatible) ───────────────────────────────────
    "lm_studio/local": {
        "name": "LM Studio (local)", "provider": "lm_studio",
        "description": "Any model loaded in LM Studio. Set LMSTUDIO_BASE_URL.",
        "tier": "local", "context": "varies", "local": True,
    },
}

DEFAULT_MODEL = "claude-sonnet-4-6"

# ─── Provider key mapping ─────────────────────────────────────────────────────

ANTHROPIC_MODELS = {k for k, v in AVAILABLE_MODELS.items() if v.get("provider") == "anthropic"}
LOCAL_MODELS     = {k for k, v in AVAILABLE_MODELS.items() if v.get("local")}


def is_anthropic_model(model: str) -> bool:
    """Return True if this model string should be routed to the Anthropic client."""
    return (
        model in ANTHROPIC_MODELS
        or model.startswith("claude-")
        or model.startswith("anthropic/")
    )


# ─── Settings ─────────────────────────────────────────────────────────────────

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    HOST:      str = "127.0.0.1"
    PORT:      int = 3737
    LOG_LEVEL: str = "info"

    # Anthropic
    ANTHROPIC_API_KEY:   str = "sk-ant-placeholder"
    ANTHROPIC_MODEL:     str = DEFAULT_MODEL
    ANTHROPIC_MAX_TOKENS: int = 4096

    # OpenAI
    OPENAI_API_KEY: str = ""

    # Google (Gemini)
    GOOGLE_API_KEY: str = ""

    # Mistral
    MISTRAL_API_KEY: str = ""

    # Groq
    GROQ_API_KEY: str = ""

    # xAI
    XAI_API_KEY: str = ""

    # Cohere
    COHERE_API_KEY: str = ""

    # Together AI
    TOGETHER_API_KEY: str = ""

    # Fireworks AI
    FIREWORKS_API_KEY: str = ""

    # Local model endpoints
    OLLAMA_BASE_URL:   str = "http://localhost:11434"
    LMSTUDIO_BASE_URL: str = "http://localhost:1234/v1"

    # Obsidian Local REST API (requires "Local REST API" community plugin)
    OBSIDIAN_API_KEY: str = ""
    OBSIDIAN_PORT:    int = 27123

    # Telegram bot (direct integration -- set token in .env)
    TELEGRAM_BOT_TOKEN: str = ""

    # Paths (relative to project root, resolved at runtime)
    VAULT_PATH:  str = "./vault"
    WATCH_PATH:  str = "./watch"
    UPLOAD_PATH: str = "./uploads"
    DATA_DIR:    str = "./data"
    LOG_DIR:     str = "./logs"
    MEGAMEM_DIR: str = "./megamem"

    # Neo4j MegaMem (Athena's persistent graph memory)
    NEO4J_URI:              str  = "bolt://127.0.0.1:7687"
    NEO4J_USER:             str  = "neo4j"
    NEO4J_PASS:             str  = "athena2026"
    NEO4J_ENABLED:          bool = True
    # MemPalace rolling compressor settings
    MEM_PALACE_THRESHOLD:   int  = 40   # compress when context exceeds N turns
    MEM_PALACE_KEEP:        int  = 10   # keep last N turns in full

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Security / rate limiting
    RATE_LIMIT_RPM:   int = 30
    MAX_TOKENS:       int = 4096
    SESSION_SECRET:   str = "helix-secret-2026"
    MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024   # 50 MB
    ALLOWED_ORIGINS:  str = "*"

    # Agent tuning
    AGENT_MAX_ITERATIONS:  int = 10
    AGENT_TIMEOUT_SECONDS: int = 120   # overall wall-clock limit per run
    TOOL_TIMEOUT_SECONDS:  int = 30    # per-tool-call limit

    @property
    def vault_path_abs(self) -> str:
        return str(Path(self.VAULT_PATH).resolve())

    @property
    def upload_path_abs(self) -> str:
        return str(Path(self.UPLOAD_PATH).resolve())

    @property
    def watch_path_abs(self) -> str:
        return str(Path(self.WATCH_PATH).resolve())

    @property
    def megamem_path_abs(self) -> str:
        return str(Path(self.MEGAMEM_DIR).resolve())

    @property
    def active_model_info(self) -> Dict[str, str]:
        return AVAILABLE_MODELS.get(
            self.ANTHROPIC_MODEL,
            {"name": self.ANTHROPIC_MODEL, "tier": "custom",
             "description": "Custom / unlisted model.", "provider": "unknown"},
        )

    def provider_api_key(self, provider: str) -> str:
        """Return the configured API key for a given provider name."""
        mapping = {
            "openai":      self.OPENAI_API_KEY,
            "google":      self.GOOGLE_API_KEY,
            "mistral":     self.MISTRAL_API_KEY,
            "groq":        self.GROQ_API_KEY,
            "xai":         self.XAI_API_KEY,
            "cohere":      self.COHERE_API_KEY,
            "together_ai": self.TOGETHER_API_KEY,
            "fireworks_ai":self.FIREWORKS_API_KEY,
            "anthropic":   self.ANTHROPIC_API_KEY,
        }
        return mapping.get(provider, "")


@lru_cache
def get_settings() -> Settings:
    return Settings()


class _SettingsProxy:
    """Thin proxy so `settings.X` always calls get_settings() at access time."""
    def __getattr__(self, name: str):
        return getattr(get_settings(), name)


settings = _SettingsProxy()
