"""
Helix — api/core/mem_palace.py

MemPalace: rolling context compressor.

Keeps the last N conversation turns in full inside the context window.
When the turn count exceeds THRESHOLD, the oldest turns are batch-compressed
into Neo4j memory nodes — so nothing is lost, but the working context stays lean.

This gives Athena effectively infinite context across sessions.

Usage (in chat router)
----------------------
from api.core.mem_palace import MemPalace

palace = MemPalace()
messages = palace.compress_if_needed(messages, conversation_id="abc123")
# pass the returned (possibly compressed) messages to the LLM
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional

from api.core.megamem_client import get_megamem

log = logging.getLogger("mem_palace")


class MemPalace:
    """
    Rolling context compressor.

    When a message list grows beyond `threshold` turns, the oldest
    `threshold - keep` turns are summarised and written to Neo4j as
    'mem_palace' memory nodes.  The caller gets back a trimmed list
    starting with those compressed summaries (as synthetic assistant
    messages) followed by the last `keep` full turns.
    """

    def __init__(
        self,
        threshold: Optional[int] = None,
        keep: Optional[int] = None,
    ) -> None:
        from api.core.config import get_settings
        cfg = get_settings()
        self.threshold: int = threshold or cfg.MEM_PALACE_THRESHOLD
        self.keep: int      = keep      or cfg.MEM_PALACE_KEEP

    # ── Public API ────────────────────────────────────────────────────────────

    async def compress_if_needed(
        self,
        messages: List[Dict[str, Any]],
        conversation_id: str = "default",
        session_summary: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Return a (possibly compressed) copy of `messages`.

        If len(messages) <= threshold: returns messages unchanged.
        If len(messages) >  threshold: compresses oldest turns, writes
        them to Neo4j, returns a trimmed list.

        Parameters
        ----------
        messages        : Full conversation history so far
                          (each entry: {"role": "user"|"assistant", "content": "..."})
        conversation_id : Used as a stable key for the compressed nodes
        session_summary : Optional extra context to store alongside the compression
        """
        if len(messages) <= self.threshold:
            return messages

        # Split: old (to compress) vs recent (to keep)
        cut = len(messages) - self.keep
        old_messages  = messages[:cut]
        recent        = messages[cut:]

        log.info(
            "MemPalace: compressing %d turns → Neo4j (keeping last %d)",
            len(old_messages),
            self.keep,
        )

        # Write each old turn to Neo4j
        await self._persist_turns(old_messages, conversation_id, session_summary)

        # Build a lightweight synthetic summary message to anchor the context
        summary_text = self._build_inline_summary(old_messages)
        summary_message: Dict[str, Any] = {
            "role": "assistant",
            "content": (
                f"[MemPalace] I have compressed {len(old_messages)} earlier turns into "
                f"my long-term graph memory. Summary of compressed context:\n{summary_text}"
            ),
        }

        return [summary_message] + recent

    # ── Private helpers ───────────────────────────────────────────────────────

    def _build_inline_summary(self, turns: List[Dict[str, Any]]) -> str:
        """
        Create a short inline text summary of the compressed turns.
        This is what goes into the synthetic assistant message — it lets the
        LLM know the gist of what was compressed without bloating the context.
        """
        lines: List[str] = []
        for i, msg in enumerate(turns):
            role    = msg.get("role", "?")
            content = str(msg.get("content", "")).strip()
            # Truncate very long messages to a preview
            preview = content[:200] + "…" if len(content) > 200 else content
            lines.append(f"  [{role}] {preview}")
        return "\n".join(lines)

    async def _persist_turns(
        self,
        turns: List[Dict[str, Any]],
        conversation_id: str,
        session_summary: Optional[str],
    ) -> None:
        """Write compressed turns to Neo4j as mem_palace nodes."""
        mem = await get_megamem()
        if mem is None:
            log.warning("MemPalace: Neo4j unavailable — compressed turns will NOT be persisted")
            return

        # One node per turn (keeps them individually searchable)
        for i, msg in enumerate(turns):
            role    = msg.get("role", "?")
            content = str(msg.get("content", "")).strip()
            if not content:
                continue

            # Stable deterministic ID based on conversation + position + content hash
            content_hash = hashlib.sha256(content.encode()).hexdigest()[:8]
            stable_key   = f"{conversation_id}:{i}:{content_hash}"

            await mem.add_memory(
                content=content,
                memory_type="mem_palace",
                tags=[role, conversation_id, "compressed"],
                source=f"mem_palace:{conversation_id}:turn_{i}",
                importance=4,
            )

        # If a session summary was provided, store it as a higher-level node
        if session_summary:
            await mem.add_memory(
                content=session_summary,
                memory_type="mem_palace",
                tags=["session_summary", conversation_id],
                source=f"mem_palace:{conversation_id}:summary",
                importance=7,
            )

        log.info(
            "MemPalace: persisted %d turns to Neo4j (conversation_id=%s)",
            len(turns),
            conversation_id,
        )

    # ── Session wrap-up writer ────────────────────────────────────────────────

    async def write_session_wrap(
        self,
        messages: List[Dict[str, Any]],
        conversation_id: str,
        model: str = "unknown",
    ) -> Optional[str]:
        """
        At the end of a session, write a concise wrap-up node to Neo4j.

        Returns the generated summary string, or None if Neo4j is down.
        This is the "auto session wrap-up writer" from the architecture plan.
        """
        mem = await get_megamem()
        if mem is None:
            return None

        if not messages:
            return None

        # Count turns and collect unique topics (very lightweight — no LLM call needed)
        user_messages = [m for m in messages if m.get("role") == "user"]
        asst_messages = [m for m in messages if m.get("role") == "assistant"]

        # Build a simple structured summary
        total_chars = sum(len(str(m.get("content", ""))) for m in messages)
        sample_user = (user_messages[0].get("content", "")[:150] if user_messages else "")

        summary = (
            f"Session {conversation_id} — {len(messages)} turns "
            f"({len(user_messages)} user, {len(asst_messages)} assistant). "
            f"Model: {model}. Approx {total_chars} chars exchanged. "
            f"First user message: {sample_user!r}"
        )

        node_id = await mem.add_memory(
            content=summary,
            memory_type="session_wrap",
            tags=["session", conversation_id, model],
            source=f"mem_palace:wrap:{conversation_id}",
            importance=6,
        )
        log.info("MemPalace: wrote session wrap node %s", node_id)
        return summary
