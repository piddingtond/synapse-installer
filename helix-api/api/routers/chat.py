"""
Helix API -- routers/chat.py
Streaming chat via SSE -- all providers + MemBoot + MemPalace
"""

from __future__ import annotations
import json
import logging
import uuid
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from api.core.anthropic_client import stream_chat, get_client, sse_error, sse_done
from api.core.llm_client import stream_chat_multi, complete_chat_multi
from api.core.config import get_settings, is_anthropic_model
from api.core.redis_client import get_redis
from api.core.memboot import build_system_prompt
from api.core.mem_palace import MemPalace

logger = logging.getLogger("helix.chat")
router = APIRouter()
HISTORY_TTL = 60 * 60 * 24


class Message(BaseModel):
    role:    str
    content: str


class ChatRequest(BaseModel):
    messages:        List[Message] = Field(...)
    system:          Optional[str] = None
    model:           Optional[str] = None
    max_tokens:      Optional[int] = None
    conversation_id: Optional[str] = None

    @field_validator("messages")
    @classmethod
    def messages_not_empty(cls, v):
        if not v:
            raise ValueError("messages list must not be empty")
        return v


class ChatCompleteRequest(ChatRequest):
    pass


async def _history_key(conv_id):
    return f"helix:conv:{conv_id}"


async def _load_history(conv_id):
    r = await get_redis()
    raw = await r.get(await _history_key(conv_id))
    if not raw:
        return []
    return json.loads(raw)


async def _save_history(conv_id, messages):
    r = await get_redis()
    key = await _history_key(conv_id)
    await r.set(key, json.dumps(messages), ex=HISTORY_TTL)


@router.post("/stream")
async def chat_stream(request: ChatRequest):
    """Stream SSE -- MemBoot + MemPalace enabled."""
    s = get_settings()
    model = request.model or s.ANTHROPIC_MODEL
    conv_id = request.conversation_id or str(uuid.uuid4())

    system_prompt = request.system
    if not system_prompt:
        try:
            system_prompt = await build_system_prompt()
        except Exception as exc:
            logger.warning("MemBoot failed: %s", exc)
            system_prompt = None

    history = await _load_history(conv_id) if request.conversation_id else []
    new_messages = [m.model_dump() for m in request.messages]
    all_messages = history + new_messages

    palace = MemPalace()
    all_messages = await palace.compress_if_needed(all_messages, conv_id)

    async def event_generator():
        full_response = ""
        try:
            if is_anthropic_model(model):
                async for chunk in stream_chat(
                    messages=all_messages, system=system_prompt,
                    model=model, max_tokens=request.max_tokens,
                ):
                    if '"delta":' in chunk and 'text_delta' in chunk:
                        try:
                            data = json.loads(chunk.split("data: ", 1)[1])
                            full_response += data.get("delta", "")
                        except Exception:
                            pass
                    yield chunk
            else:
                async for chunk in stream_chat_multi(
                    messages=all_messages, model=model,
                    system=system_prompt, max_tokens=request.max_tokens,
                ):
                    if '"delta":' in chunk and 'text_delta' in chunk:
                        try:
                            data = json.loads(chunk.split("data: ", 1)[1])
                            full_response += data.get("delta", "")
                        except Exception:
                            pass
                    yield chunk
        except Exception as e:
            logger.exception("Stream error: %s", e)
            yield sse_error(str(e))
        finally:
            if full_response:
                updated = all_messages + [{"role": "assistant", "content": full_response}]
                await _save_history(conv_id, updated)
                try:
                    await palace.write_session_wrap(updated, conv_id, model)
                except Exception as exc:
                    logger.debug("Session wrap failed: %s", exc)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Conversation-Id": conv_id,
            "X-Provider": "anthropic" if is_anthropic_model(model) else model.split("/")[0],
            "X-Model": model,
        },
    )


@router.post("/complete")
async def chat_complete(request: ChatCompleteRequest):
    """Non-streaming chat -- full response."""
    s = get_settings()
    model = request.model or s.ANTHROPIC_MODEL
    messages = [m.model_dump() for m in request.messages]

    try:
        if is_anthropic_model(model):
            client = get_client()
            kwargs = {
                "model": model,
                "max_tokens": request.max_tokens or s.ANTHROPIC_MAX_TOKENS,
                "messages": messages,
            }
            if request.system:
                kwargs["system"] = request.system
            response = await client.messages.create(**kwargs)
            text = "".join(b.text for b in response.content if hasattr(b, "text"))
            return {
                "content": text,
                "model": response.model,
                "provider": "anthropic",
                "usage": {
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                },
                "stop_reason": response.stop_reason,
            }
        else:
            result = await complete_chat_multi(
                messages=messages, model=model,
                system=request.system, max_tokens=request.max_tokens,
            )
            result["provider"] = model.split("/")[0] if "/" in model else "unknown"
            return result
    except Exception as e:
        logger.exception("Complete error: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history/{conv_id}")
async def get_history(conv_id: str):
    history = await _load_history(conv_id)
    return {"conversation_id": conv_id, "messages": history, "count": len(history)}


@router.delete("/history/{conv_id}")
async def delete_history(conv_id: str):
    r = await get_redis()
    key = await _history_key(conv_id)
    deleted = await r.delete(key)
    return {"conversation_id": conv_id, "deleted": bool(deleted)}
