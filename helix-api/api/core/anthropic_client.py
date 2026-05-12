"""
Helix API — core/anthropic_client.py
Shared Anthropic async client + SSE streaming helpers.

Safety controls built into stream_agent
----------------------------------------
1. Max-iterations cap     — AGENT_MAX_ITERATIONS (default 10); hard stop after N LLM calls.
2. Overall run timeout    — AGENT_TIMEOUT_SECONDS (default 120s); enforced via elapsed-time
                            check at the start of every iteration.
3. Per-tool timeout       — TOOL_TIMEOUT_SECONDS (default 30s); each tool call is wrapped in
                            asyncio.wait_for() so a hung tool can't block the run forever.
4. CancelledError         — handled in both stream_chat and stream_agent; yields a clean
                            "cancelled" SSE event and exits.
5. Stop-on-demand         — create_run() returns a (run_id, stop_event) pair.
                            stop_run(run_id) sets the event; the agent checks it at every
                            iteration boundary and exits cleanly.
"""

from __future__ import annotations
import asyncio
import json
import logging
import time
import uuid
from typing import AsyncIterator, List, Dict, Any, Optional

import anthropic
from api.core.config import settings

logger = logging.getLogger("helix.anthropic")

# ─── Singleton client ─────────────────────────────────────────────────────────

_client: anthropic.AsyncAnthropic | None = None


def get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    return _client


# ─── Run registry ─────────────────────────────────────────────────────────────
# Maps run_id -> asyncio.Event (set = stop requested)

_active_runs: dict[str, asyncio.Event] = {}


def create_run() -> tuple[str, asyncio.Event]:
    """Register a new agent run. Returns (run_id, stop_event)."""
    run_id = str(uuid.uuid4())
    event  = asyncio.Event()
    _active_runs[run_id] = event
    return run_id, event


def stop_run(run_id: str) -> bool:
    """Request cancellation of a running agent. Returns True if found."""
    event = _active_runs.get(run_id)
    if event:
        event.set()
        return True
    return False


def list_active_runs() -> list[str]:
    """Return IDs of all currently registered runs."""
    return list(_active_runs.keys())


def _cleanup_run(run_id: str | None) -> None:
    if run_id:
        _active_runs.pop(run_id, None)


# ─── SSE helpers ──────────────────────────────────────────────────────────────

def sse_event(event: str, data: Any) -> str:
    payload = json.dumps(data) if not isinstance(data, str) else data
    return f"event: {event}\ndata: {payload}\n\n"


def sse_text(delta: str) -> str:
    return sse_event("text_delta", {"delta": delta})


def sse_thinking(delta: str) -> str:
    return sse_event("thinking_delta", {"delta": delta})


def sse_tool_use(name: str, input_data: dict) -> str:
    return sse_event("tool_use", {"name": name, "input": input_data})


def sse_tool_result(tool_use_id: str, result: Any) -> str:
    return sse_event("tool_result", {"tool_use_id": tool_use_id, "result": result})


def sse_error(message: str, code: str = "error") -> str:
    return sse_event("error", {"code": code, "message": message})


def sse_done(usage: dict | None = None) -> str:
    return sse_event("done", {"usage": usage or {}})


def sse_agent_step(step: int, action: str, detail: str = "") -> str:
    return sse_event("agent_step", {"step": step, "action": action, "detail": detail})


# ─── Streaming chat (plain, no tools) ────────────────────────────────────────

async def stream_chat(
    messages: List[Dict[str, Any]],
    system: Optional[str] = None,
    model: str | None = None,
    max_tokens: int | None = None,
) -> AsyncIterator[str]:
    """Yields SSE-formatted strings for a streaming chat completion."""
    client      = get_client()
    _model      = model      or settings.ANTHROPIC_MODEL
    _max_tokens = max_tokens or settings.ANTHROPIC_MAX_TOKENS

    kwargs: Dict[str, Any] = {
        "model":      _model,
        "max_tokens": _max_tokens,
        "messages":   messages,
    }
    if system:
        kwargs["system"] = system

    try:
        async with client.messages.stream(**kwargs) as stream:
            async for event in stream:
                if hasattr(event, "type"):
                    if event.type == "content_block_delta":
                        delta = event.delta
                        if hasattr(delta, "text"):
                            yield sse_text(delta.text)
                        elif hasattr(delta, "thinking"):
                            yield sse_thinking(delta.thinking)

            final = await stream.get_final_message()
            yield sse_done({
                "input_tokens":  final.usage.input_tokens,
                "output_tokens": final.usage.output_tokens,
            })

    except asyncio.CancelledError:
        logger.info("stream_chat cancelled by client.")
        yield sse_event("cancelled", {"reason": "client_disconnect"})
    except anthropic.APIConnectionError as e:
        logger.error("Anthropic connection error: %s", e)
        yield sse_error("Cannot reach Anthropic API.", "connection_error")
    except anthropic.RateLimitError:
        yield sse_error("Rate limit exceeded. Please wait.", "rate_limit")
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API error %s: %s", e.status_code, e.message)
        yield sse_error(e.message, f"api_error_{e.status_code}")


# ─── Streaming agent (ReAct loop with tools) ─────────────────────────────────

async def stream_agent(
    messages: List[Dict[str, Any]],
    tools: List[Dict[str, Any]],
    tool_executor,                      # async (name: str, input: dict) -> Any
    system: Optional[str] = None,
    model: str | None = None,
    max_tokens: int | None = None,
    max_iterations: int | None = None,
    run_id: str | None = None,
    stop_event: asyncio.Event | None = None,
) -> AsyncIterator[str]:
    """
    ReAct-style agentic loop with streaming SSE output and safety controls.

    Safety controls (all four active):
      - Iteration cap:    stops after max_iterations LLM calls
      - Wall-clock limit: stops after AGENT_TIMEOUT_SECONDS seconds
      - Per-tool timeout: each tool call capped at TOOL_TIMEOUT_SECONDS seconds
      - Stop-on-demand:   checks stop_event at every iteration boundary

    SSE events emitted:
      agent_step, text_delta, thinking_delta,
      tool_use, tool_result, error, cancelled, done
    """
    client          = get_client()
    _model          = model          or settings.ANTHROPIC_MODEL
    _max_tokens     = max_tokens     or settings.ANTHROPIC_MAX_TOKENS
    _max_iter       = max_iterations or settings.AGENT_MAX_ITERATIONS
    _run_timeout    = settings.AGENT_TIMEOUT_SECONDS
    _tool_timeout   = settings.TOOL_TIMEOUT_SECONDS

    conversation = list(messages)
    iteration    = 0
    start_time   = time.monotonic()

    try:
        while iteration < _max_iter:

            # ── Safety check: stop requested ──────────────────────────────────
            if stop_event and stop_event.is_set():
                logger.info("Run %s stopped by request at iteration %d.", run_id, iteration)
                yield sse_error("Run stopped by request.", "stopped")
                yield sse_done()
                return

            # ── Safety check: overall wall-clock timeout ──────────────────────
            elapsed = time.monotonic() - start_time
            if elapsed >= _run_timeout:
                logger.warning("Run %s timed out after %.1fs.", run_id, elapsed)
                yield sse_error(
                    f"Agent timed out after {_run_timeout}s. "
                    f"Increase AGENT_TIMEOUT_SECONDS in .env if needed.",
                    "timeout",
                )
                yield sse_done()
                return

            iteration += 1
            yield sse_agent_step(iteration, "thinking")

            kwargs: Dict[str, Any] = {
                "model":      _model,
                "max_tokens": _max_tokens,
                "messages":   conversation,
                "tools":      tools,
            }
            if system:
                kwargs["system"] = system

            response_text   = ""
            tool_use_blocks = []
            stop_reason     = "end_turn"
            usage: dict     = {}

            # ── LLM call ──────────────────────────────────────────────────────
            try:
                async with client.messages.stream(**kwargs) as stream:
                    async for event in stream:
                        # Check stop flag during streaming too
                        if stop_event and stop_event.is_set():
                            yield sse_error("Run stopped by request.", "stopped")
                            yield sse_done()
                            return

                        if hasattr(event, "type"):
                            if event.type == "content_block_delta":
                                delta = event.delta
                                if hasattr(delta, "text"):
                                    response_text += delta.text
                                    yield sse_text(delta.text)
                                elif hasattr(delta, "thinking"):
                                    yield sse_thinking(delta.thinking)

                    final       = await stream.get_final_message()
                    stop_reason = final.stop_reason
                    usage       = {
                        "input_tokens":  final.usage.input_tokens,
                        "output_tokens": final.usage.output_tokens,
                    }
                    for block in final.content:
                        if block.type == "tool_use":
                            tool_use_blocks.append(block)

            except asyncio.CancelledError:
                logger.info("Run %s: LLM stream cancelled.", run_id)
                yield sse_event("cancelled", {"reason": "client_disconnect"})
                return
            except anthropic.APIConnectionError as exc:
                yield sse_error(str(exc), "connection_error")
                return
            except anthropic.RateLimitError:
                yield sse_error("Rate limit exceeded.", "rate_limit")
                return
            except anthropic.APIStatusError as exc:
                yield sse_error(exc.message, f"api_error_{exc.status_code}")
                return

            # ── Append assistant turn ─────────────────────────────────────────
            assistant_content = []
            if response_text:
                assistant_content.append({"type": "text", "text": response_text})
            for tb in tool_use_blocks:
                assistant_content.append({
                    "type":  "tool_use",
                    "id":    tb.id,
                    "name":  tb.name,
                    "input": tb.input,
                })
            conversation.append({"role": "assistant", "content": assistant_content})

            # ── Execute tool calls ────────────────────────────────────────────
            if tool_use_blocks:
                tool_results = []
                for tb in tool_use_blocks:
                    yield sse_tool_use(tb.name, tb.input)
                    yield sse_agent_step(iteration, "tool_call", tb.name)

                    # Per-tool timeout
                    try:
                        result = await asyncio.wait_for(
                            tool_executor(tb.name, tb.input),
                            timeout=_tool_timeout,
                        )
                    except asyncio.TimeoutError:
                        result = (
                            f"Tool '{tb.name}' timed out after {_tool_timeout}s. "
                            "Try a simpler query or increase TOOL_TIMEOUT_SECONDS."
                        )
                        logger.warning("Run %s: tool '%s' timed out.", run_id, tb.name)
                    except asyncio.CancelledError:
                        yield sse_event("cancelled", {"reason": "client_disconnect"})
                        return
                    except Exception as exc:
                        logger.error("Run %s: tool '%s' raised: %s", run_id, tb.name, exc)
                        result = f"Tool error: {exc}"

                    yield sse_tool_result(tb.id, result)
                    tool_results.append({
                        "type":        "tool_result",
                        "tool_use_id": tb.id,
                        "content":     str(result),
                    })

                conversation.append({"role": "user", "content": tool_results})
                continue  # next iteration

            # ── No tool calls → done ──────────────────────────────────────────
            yield sse_done(usage)
            return

        # ── Max iterations exceeded ───────────────────────────────────────────
        yield sse_error(
            f"Agent exceeded {_max_iter} iterations without completing. "
            "Increase AGENT_MAX_ITERATIONS in .env if the task genuinely needs more steps.",
            "max_iterations",
        )
        yield sse_done()

    finally:
        _cleanup_run(run_id)
