"""
Helix API -- api/routers/telegram.py

Direct Telegram bot integration.
Receives webhook updates from Telegram, routes them through the full
Athena pipeline (MemBoot system prompt + MemPalace compression), and
sends responses back to the user.

Endpoints
---------
POST /telegram/webhook   -- Telegram calls this with every incoming message
POST /telegram/send      -- Send a message to a chat_id programmatically
GET  /telegram/status    -- Bot info + webhook status
POST /telegram/set_webhook -- Register the webhook URL with Telegram

Setup
-----
1. Set TELEGRAM_BOT_TOKEN in .env
2. Expose Helix to the internet (ngrok, Cloudflare Tunnel, etc.)
3. POST /telegram/set_webhook?url=https://your-domain.com/telegram/webhook
   OR call it from configure_anthropic.ps1 once the tunnel is live.

The bot responds to every private message and group mention.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api.core.config import get_settings
from api.core.memboot import build_system_prompt
from api.core.mem_palace import MemPalace
from api.core.megamem_client import get_megamem

log = logging.getLogger("helix.telegram")
router = APIRouter()


# -- Telegram API helpers -----------------------------------------------------

def _tg_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{token}/{method}"


async def _tg_call(token: str, method: str, payload: Dict[str, Any]) -> Dict:
    """Make an async call to the Telegram Bot API."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(_tg_url(token, method), json=payload)
        r.raise_for_status()
        return r.json()


async def send_message(token: str, chat_id: int, text: str,
                       parse_mode: str = "Markdown") -> None:
    """Send a text message to a Telegram chat."""
    # Telegram has a 4096-char limit per message -- split if needed
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for chunk in chunks:
        try:
            await _tg_call(token, "sendMessage", {
                "chat_id":    chat_id,
                "text":       chunk,
                "parse_mode": parse_mode,
            })
        except Exception as exc:
            log.warning("sendMessage failed (parse_mode=%s): %s -- retrying plain", parse_mode, exc)
            try:
                await _tg_call(token, "sendMessage", {
                    "chat_id": chat_id,
                    "text":    chunk,
                })
            except Exception as exc2:
                log.error("sendMessage plain also failed: %s", exc2)


async def send_typing(token: str, chat_id: int) -> None:
    """Show typing indicator."""
    try:
        await _tg_call(token, "sendChatAction",
                       {"chat_id": chat_id, "action": "typing"})
    except Exception:
        pass


# -- Chat pipeline ------------------------------------------------------------

async def _run_chat(user_text: str, chat_id: int, username: str) -> str:
    """
    Run user_text through the full Athena pipeline:
      MemBoot system prompt + history + MemPalace compression -> Claude -> response
    """
    from api.core.anthropic_client import get_client
    from api.core.config import get_settings, is_anthropic_model
    from api.core.llm_client import complete_chat_multi

    s = get_settings()

    # Conversation key is per chat_id (persists across Telegram sessions)
    conv_key = f"telegram:{chat_id}"

    # Load history from Neo4j recent memory (lightweight)
    history: list = []
    mem = await get_megamem()
    if mem:
        recent = await mem.search_memories(conv_key, limit=10,
                                           memory_type="mem_palace")
        # Reconstruct minimal history from stored turns
        for node in reversed(recent[-6:]):  # last 3 exchanges max
            content = node.get("content", "")
            tags_raw = node.get("tags", "[]")
            try:
                tags = json.loads(tags_raw) if isinstance(tags_raw, str) else tags_raw
            except Exception:
                tags = []
            role = "user" if "user" in tags else "assistant"
            if content:
                history.append({"role": role, "content": content})

    # Build system prompt from graph
    system_prompt = await build_system_prompt(
        extra_instructions=(
            f"You are responding via Telegram to user @{username} (chat_id={chat_id}). "
            "Keep responses concise -- Telegram has a 4096-char limit. "
            "Use plain text or Markdown. Avoid very long bullet lists."
        )
    )

    messages = history + [{"role": "user", "content": user_text}]

    # MemPalace compression
    palace = MemPalace()
    messages = await palace.compress_if_needed(messages, conv_key)

    model = s.ANTHROPIC_MODEL

    try:
        if is_anthropic_model(model):
            client = get_client()
            response = await client.messages.create(
                model      = model,
                max_tokens = 1024,
                system     = system_prompt,
                messages   = messages,
            )
            reply = "".join(b.text for b in response.content if hasattr(b, "text"))
        else:
            result = await complete_chat_multi(
                messages   = messages,
                model      = model,
                system     = system_prompt,
                max_tokens = 1024,
            )
            reply = result.get("content", "")
    except Exception as exc:
        log.exception("Chat pipeline error: %s", exc)
        reply = "Sorry, I hit an error processing that. Please try again."

    # Persist this exchange to Neo4j
    if mem and reply:
        await mem.add_memory(user_text,  memory_type="mem_palace",
                             tags=["user", conv_key], source="telegram", importance=4)
        await mem.add_memory(reply,      memory_type="mem_palace",
                             tags=["assistant", conv_key], source="telegram", importance=4)

    return reply


# -- Background task (so webhook returns 200 fast) ----------------------------

async def _handle_message_bg(token: str, chat_id: int, username: str,
                              text: str, bot_username: str) -> None:
    """Process a Telegram message in the background."""
    await send_typing(token, chat_id)
    try:
        reply = await _run_chat(text, chat_id, username)
    except Exception as exc:
        log.exception("Background handler error: %s", exc)
        reply = "Something went wrong on my end. Please try again."
    await send_message(token, chat_id, reply)


# -- Routes -------------------------------------------------------------------

@router.post("/webhook")
async def telegram_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Telegram calls this endpoint with every update.
    Returns 200 immediately; processing happens in the background.
    """
    s = get_settings()
    token = s.TELEGRAM_BOT_TOKEN if hasattr(s, "TELEGRAM_BOT_TOKEN") else ""
    if not token:
        # Gracefully ignore if not configured
        return JSONResponse({"ok": True})

    try:
        update = await request.json()
    except Exception:
        return JSONResponse({"ok": True})

    # Only handle text messages
    message = update.get("message") or update.get("edited_message")
    if not message:
        return JSONResponse({"ok": True})

    text = message.get("text", "").strip()
    if not text:
        return JSONResponse({"ok": True})

    chat    = message.get("chat", {})
    chat_id = chat.get("id")
    user    = message.get("from", {})
    username = user.get("username") or user.get("first_name") or "unknown"

    if not chat_id:
        return JSONResponse({"ok": True})

    # Skip bot's own messages
    if user.get("is_bot"):
        return JSONResponse({"ok": True})

    # In groups, only respond to @mentions or replies to bot
    if chat.get("type") in ("group", "supergroup"):
        bot_username = ""  # resolved at runtime in a full deployment
        mentioned = f"@{bot_username}" in text if bot_username else False
        reply_to = message.get("reply_to_message", {})
        replying_to_bot = reply_to.get("from", {}).get("is_bot", False)
        if not mentioned and not replying_to_bot:
            return JSONResponse({"ok": True})
        # Strip the mention from the text
        text = text.replace(f"@{bot_username}", "").strip()

    log.info("Telegram message from @%s (chat=%s): %s", username, chat_id,
             text[:80])

    background_tasks.add_task(
        _handle_message_bg, token, chat_id, username, text, ""
    )

    return JSONResponse({"ok": True})


class SendRequest(BaseModel):
    chat_id:    int
    text:       str
    parse_mode: Optional[str] = "Markdown"


@router.post("/send")
async def telegram_send(req: SendRequest):
    """
    Programmatically send a Telegram message to any chat_id.
    Useful for Athena to push alerts or reports proactively.
    """
    s = get_settings()
    token = getattr(s, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise HTTPException(503, "TELEGRAM_BOT_TOKEN not configured")
    await send_message(token, req.chat_id, req.text, req.parse_mode or "Markdown")
    return {"ok": True, "chat_id": req.chat_id}


@router.get("/status")
async def telegram_status():
    """Bot info and webhook registration status."""
    s = get_settings()
    token = getattr(s, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        return {"configured": False, "reason": "TELEGRAM_BOT_TOKEN not set"}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            me   = (await client.get(_tg_url(token, "getMe"))).json()
            hook = (await client.get(_tg_url(token, "getWebhookInfo"))).json()
        return {
            "configured":    True,
            "bot_username":  me.get("result", {}).get("username"),
            "bot_name":      me.get("result", {}).get("first_name"),
            "webhook_url":   hook.get("result", {}).get("url"),
            "pending_count": hook.get("result", {}).get("pending_update_count", 0),
            "last_error":    hook.get("result", {}).get("last_error_message"),
        }
    except Exception as exc:
        return {"configured": True, "error": str(exc)}


class WebhookRequest(BaseModel):
    url: str


@router.post("/set_webhook")
async def set_webhook(req: WebhookRequest):
    """
    Register a public HTTPS URL as Telegram's webhook.
    Call once after exposing Helix via ngrok / Cloudflare Tunnel.

    Example:
      POST /telegram/set_webhook
      {"url": "https://your-tunnel.ngrok.io/telegram/webhook"}
    """
    s = get_settings()
    token = getattr(s, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise HTTPException(503, "TELEGRAM_BOT_TOKEN not configured")
    result = await _tg_call(token, "setWebhook",
                            {"url": req.url, "allowed_updates": ["message"]})
    return result
