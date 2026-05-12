"""
Helix API — core/llm_client.py
Unified multi-provider LLM streaming client via LiteLLM.

Supports any model string accepted by LiteLLM:
  openai/gpt-4o
  gemini/gemini-2.5-pro-preview-03-25
  mistral/mistral-large-latest
  groq/llama-3.3-70b-versatile
  xai/grok-3
  cohere/command-r-plus-08-2024
  together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo
  ollama/llama3.2           (requires Ollama running locally)
  lm_studio/local           (requires LM Studio running locally)

Emits the same SSE event format as anthropic_client.py so the chat
router does not need to know which provider is active.
"""

from __future__ import annotations
import logging
import os
from typing import AsyncIterator, List, Dict, Any, Optional

from api.core.anthropic_client import sse_text, sse_done, sse_error
from api.core.config import get_settings

logger = logging.getLogger("helix.llm")


def _configure_litellm(provider: str) -> None:
    """Push provider API keys into the environment so LiteLLM picks them up."""
    s = get_settings()
    env_map: Dict[str, str] = {
        "openai":      ("OPENAI_API_KEY",      s.OPENAI_API_KEY),
        "google":      ("GEMINI_API_KEY",       s.GOOGLE_API_KEY),
        "mistral":     ("MISTRAL_API_KEY",      s.MISTRAL_API_KEY),
        "groq":        ("GROQ_API_KEY",         s.GROQ_API_KEY),
        "xai":         ("XAI_API_KEY",          s.XAI_API_KEY),
        "cohere":      ("COHERE_API_KEY",        s.COHERE_API_KEY),
        "together_ai": ("TOGETHERAI_API_KEY",   s.TOGETHER_API_KEY),
        "fireworks_ai":("FIREWORKS_AI_API_KEY", s.FIREWORKS_API_KEY),
    }
    if provider in env_map:
        env_var, value = env_map[provider]
        if value and not os.environ.get(env_var):
            os.environ[env_var] = value

    # Local model base URL overrides
    if provider == "ollama":
        os.environ.setdefault("OLLAMA_API_BASE", s.OLLAMA_BASE_URL)
    if provider == "lm_studio":
        os.environ.setdefault("OPENAI_API_BASE", s.LMSTUDIO_BASE_URL)
        os.environ.setdefault("OPENAI_API_KEY",  "lm-studio")


def _detect_provider(model: str) -> str:
    """Extract provider name from a LiteLLM model string."""
    if "/" in model:
        return model.split("/")[0]
    return "unknown"


async def stream_chat_multi(
    messages:   List[Dict[str, Any]],
    model:      str,
    system:     Optional[str] = None,
    max_tokens: Optional[int] = None,
) -> AsyncIterator[str]:
    """
    Stream a chat completion for any non-Anthropic provider via LiteLLM.

    Yields SSE-formatted strings (same format as anthropic_client.stream_chat):
      text_delta     {"delta": "..."}
      error          {"code": "...", "message": "..."}
      done           {"usage": {"input_tokens": N, "output_tokens": N}}
    """
    try:
        import litellm
        litellm.drop_params = True   # ignore unsupported params silently
    except ImportError:
        yield sse_error(
            "litellm is not installed. Run: pip install litellm",
            "import_error",
        )
        return

    s = get_settings()
    _max_tokens = max_tokens or s.ANTHROPIC_MAX_TOKENS
    provider    = _detect_provider(model)

    _configure_litellm(provider)

    # Build messages — system prompt goes first as a system role message
    all_messages: List[Dict[str, Any]] = []
    if system:
        all_messages.append({"role": "system", "content": system})
    all_messages.extend(messages)

    try:
        response = await litellm.acompletion(
            model      = model,
            messages   = all_messages,
            max_tokens = _max_tokens,
            stream     = True,
        )

        input_tokens  = 0
        output_tokens = 0

        async for chunk in response:
            choice = chunk.choices[0] if chunk.choices else None
            if choice is None:
                continue

            delta = choice.delta
            if delta and delta.content:
                yield sse_text(delta.content)

            # Some providers send usage in the final chunk
            if hasattr(chunk, "usage") and chunk.usage:
                usage = chunk.usage
                input_tokens  = getattr(usage, "prompt_tokens",     0) or 0
                output_tokens = getattr(usage, "completion_tokens", 0) or 0

        yield sse_done({"input_tokens": input_tokens, "output_tokens": output_tokens})

    except Exception as e:
        logger.error("LiteLLM error [%s / %s]: %s", provider, model, e)
        msg = str(e)
        # Give friendlier messages for common issues
        if "api_key" in msg.lower() or "apikey" in msg.lower() or "401" in msg:
            msg = f"API key not configured for provider '{provider}'. Set the key in your .env file."
        elif "connection" in msg.lower() or "refused" in msg.lower():
            msg = f"Cannot reach '{provider}' endpoint. Is the server running?"
        yield sse_error(msg, f"{provider}_error")


async def complete_chat_multi(
    messages:   List[Dict[str, Any]],
    model:      str,
    system:     Optional[str] = None,
    max_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Non-streaming chat completion for any non-Anthropic provider.
    Returns dict with keys: content, model, usage, stop_reason.
    """
    try:
        import litellm
        litellm.drop_params = True
    except ImportError:
        raise RuntimeError("litellm is not installed. Run: pip install litellm")

    s = get_settings()
    _max_tokens = max_tokens or s.ANTHROPIC_MAX_TOKENS
    provider    = _detect_provider(model)

    _configure_litellm(provider)

    all_messages: List[Dict[str, Any]] = []
    if system:
        all_messages.append({"role": "system", "content": system})
    all_messages.extend(messages)

    response = await litellm.acompletion(
        model      = model,
        messages   = all_messages,
        max_tokens = _max_tokens,
        stream     = False,
    )

    content = ""
    if response.choices:
        msg = response.choices[0].message
        content = msg.content or ""

    usage = {}
    if hasattr(response, "usage") and response.usage:
        usage = {
            "input_tokens":  getattr(response.usage, "prompt_tokens",     0),
            "output_tokens": getattr(response.usage, "completion_tokens", 0),
        }

    stop_reason = None
    if response.choices:
        stop_reason = response.choices[0].finish_reason

    return {
        "content":     content,
        "model":       response.model or model,
        "usage":       usage,
        "stop_reason": stop_reason,
    }
