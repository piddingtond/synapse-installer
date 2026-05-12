"""
Helix API — routers/ws.py
WebSocket endpoint for real-time bidirectional streaming.

WS /ws/chat                  — streaming chat over WebSocket
WS /ws/agent                 — streaming agent over WebSocket

Message protocol (JSON):
  Client → Server:
    { "type": "chat",  "messages": [...], "system": "...", "conversation_id": "..." }
    { "type": "agent", "messages": [...], "system": "...", "tools": [...] }
    { "type": "ping" }
    { "type": "cancel" }

  Server → Client:
    { "type": "text_delta",     "delta": "..." }
    { "type": "thinking_delta", "delta": "..." }
    { "type": "tool_use",       "name": "...", "input": {...} }
    { "type": "tool_result",    "tool_use_id": "...", "result": "..." }
    { "type": "agent_step",     "step": N, "action": "...", "detail": "..." }
    { "type": "done",           "usage": {...} }
    { "type": "error",          "code": "...", "message": "..." }
    { "type": "pong" }
"""

from __future__ import annotations
import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from api.core.anthropic_client import stream_chat, stream_agent
from api.routers.agent import execute_tool, TOOL_DEFINITIONS

logger = logging.getLogger("helix.ws")
router = APIRouter()


def _parse_sse_chunk(chunk: str) -> dict | None:
    """Convert an SSE chunk string into a plain dict for WebSocket delivery."""
    try:
        lines = chunk.strip().split("\n")
        event = next((l[7:] for l in lines if l.startswith("event: ")), "unknown")
        data_line = next((l[6:] for l in lines if l.startswith("data: ")), "{}")
        data = json.loads(data_line)
        return {"type": event, **data}
    except Exception:
        return None


async def _send(ws: WebSocket, payload: dict) -> None:
    try:
        await ws.send_json(payload)
    except Exception:
        pass


# ─── WS /ws/chat ─────────────────────────────────────────────────────────────

@router.websocket("/ws/chat")
async def ws_chat(websocket: WebSocket):
    await websocket.accept()
    logger.info("WS /ws/chat connected: %s", websocket.client)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await _send(websocket, {"type": "error", "message": "Invalid JSON"})
                continue

            if msg.get("type") == "ping":
                await _send(websocket, {"type": "pong"})
                continue

            if msg.get("type") != "chat":
                await _send(websocket, {"type": "error", "message": f"Unknown type: {msg.get('type')}"})
                continue

            messages   = msg.get("messages", [])
            system     = msg.get("system")
            model      = msg.get("model")
            max_tokens = msg.get("max_tokens")

            # Stream and forward each SSE event as a WS message
            async for chunk in stream_chat(
                messages   = messages,
                system     = system,
                model      = model,
                max_tokens = max_tokens,
            ):
                parsed = _parse_sse_chunk(chunk)
                if parsed:
                    await _send(websocket, parsed)

    except WebSocketDisconnect:
        logger.info("WS /ws/chat disconnected")
    except Exception as e:
        logger.exception("WS /ws/chat error: %s", e)
        try:
            await _send(websocket, {"type": "error", "message": str(e)})
            await websocket.close()
        except Exception:
            pass


# ─── WS /ws/agent ────────────────────────────────────────────────────────────

@router.websocket("/ws/agent")
async def ws_agent(websocket: WebSocket):
    await websocket.accept()
    logger.info("WS /ws/agent connected: %s", websocket.client)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await _send(websocket, {"type": "error", "message": "Invalid JSON"})
                continue

            if msg.get("type") == "ping":
                await _send(websocket, {"type": "pong"})
                continue

            if msg.get("type") != "agent":
                await _send(websocket, {"type": "error", "message": f"Unknown type: {msg.get('type')}"})
                continue

            messages       = msg.get("messages", [])
            system         = msg.get("system")
            model          = msg.get("model")
            max_tokens     = msg.get("max_tokens")
            max_iterations = msg.get("max_iterations")
            tool_filter    = msg.get("tools")   # optional list of tool names

            tools = TOOL_DEFINITIONS
            if tool_filter:
                tools = [t for t in TOOL_DEFINITIONS if t["name"] in tool_filter]

            async for chunk in stream_agent(
                messages       = messages,
                tools          = tools,
                tool_executor  = execute_tool,
                system         = system,
                model          = model,
                max_tokens     = max_tokens,
                max_iterations = max_iterations,
            ):
                parsed = _parse_sse_chunk(chunk)
                if parsed:
                    await _send(websocket, parsed)

    except WebSocketDisconnect:
        logger.info("WS /ws/agent disconnected")
    except Exception as e:
        logger.exception("WS /ws/agent error: %s", e)
        try:
            await _send(websocket, {"type": "error", "message": str(e)})
            await websocket.close()
        except Exception:
            pass
