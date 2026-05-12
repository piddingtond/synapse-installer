"""
Helix — api/core/memboot.py

MemBoot: graph-backed session context loader.

At the start of every chat session, MemBoot queries Neo4j and builds a rich
system-prompt prefix from the live graph.  This completely replaces the flat
SOUL.md / USER.md / IDENTITY.md files that OpenClaw uses — those files get
wiped on reinstall, the graph never does.

Usage (in chat router)
----------------------
from api.core.memboot import build_system_prompt

system_prompt = await build_system_prompt()
# inject as the first system message in the LLM call
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from api.core.megamem_client import get_megamem

log = logging.getLogger("memboot")


# ── Formatting helpers ────────────────────────────────────────────────────────

def _fmt_nodes(nodes: List[Dict[str, Any]], label: str) -> str:
    """Turn a list of memory nodes into a readable block."""
    if not nodes:
        return ""
    lines = [f"## {label}"]
    for n in nodes:
        content = n.get("content", "").strip()
        if content:
            lines.append(f"- {content}")
    return "\n".join(lines)


# ── Core boot prompt builder ──────────────────────────────────────────────────

_FALLBACK_PROMPT = """
You are Athena, a highly capable AI agent.
Your memory graph is currently unavailable — Neo4j may still be starting.
Proceed with best-effort assistance and retry memory operations as needed.
""".strip()


async def build_system_prompt(extra_instructions: str = "") -> str:
    """
    Query Neo4j and return a fully-formed system prompt string.

    Falls back gracefully if Neo4j is offline — the chat still works,
    just without long-term memory context.
    """
    mem = await get_megamem()
    if mem is None:
        log.warning("MemBoot: Neo4j unavailable, using fallback prompt")
        return _FALLBACK_PROMPT + ("\n\n" + extra_instructions if extra_instructions else "")

    try:
        ctx = await mem.boot_context()
    except Exception as exc:
        log.warning("MemBoot: error fetching boot context: %s", exc)
        return _FALLBACK_PROMPT + ("\n\n" + extra_instructions if extra_instructions else "")

    sections: List[str] = []

    # ── Identity ─────────────────────────────────────────────────────────────
    identity_block = _fmt_nodes(ctx.get("identity", []), "Identity")
    if identity_block:
        sections.append(identity_block)
    else:
        # Hardcoded fallback if identity nodes haven't been seeded yet
        sections.append(
            "## Identity\n"
            "- You are Athena, an advanced AI agent built by the operator.\n"
            "- You are persistent, autonomous, and memory-driven.\n"
            "- You operate across Obsidian, Telegram, Discord, and the Mission Control dashboard.\n"
            "- Your memory lives in a Neo4j graph — you do NOT rely on flat files.\n"
            "- You have three tiers of autonomy: Tier 1 (full auto), "
            "Tier 2 (proceed + report), Tier 3 (explicit approval required)."
        )

    # ── User profile ──────────────────────────────────────────────────────────
    user_block = _fmt_nodes(ctx.get("user", []), "About the operator")
    if user_block:
        sections.append(user_block)
    else:
        sections.append(
            "## About the operator\n"
            "- Name: the operator  |  Email: <your-email>\n"
            "- Timezone: Europe/London (UTC+1 BST)\n"
            "- Prefers direct, no-fluff responses.\n"
            "- Remote access via Telegram & Discord; local access via Obsidian & Mission Control."
        )

    # ── Current missions ──────────────────────────────────────────────────────
    mission_block = _fmt_nodes(ctx.get("mission", []), "Current Missions")
    if mission_block:
        sections.append(mission_block)

    # ── Active strategies ─────────────────────────────────────────────────────
    strategy_block = _fmt_nodes(ctx.get("strategy", []), "Active Strategies")
    if strategy_block:
        sections.append(strategy_block)

    # ── Recent memory (lightweight awareness) ─────────────────────────────────
    recent = ctx.get("recent", [])
    if recent:
        lines = ["## Recent Memory (last 10 nodes)"]
        for n in recent:
            mtype   = n.get("memory_type", "general")
            content = n.get("content", "").strip()
            ts      = n.get("created_at", "")[:10]  # date only
            if content:
                lines.append(f"- [{mtype}] ({ts}) {content}")
        sections.append("\n".join(lines))

    # ── Memory stats ──────────────────────────────────────────────────────────
    try:
        total = await mem.count()
        sections.append(
            f"## Memory Graph Stats\n"
            f"- Total nodes in graph: {total}\n"
            f"- Graph URI: bolt://127.0.0.1:7687\n"
            f"- Graph UI:  http://127.0.0.1:8899/memory-graph.html"
        )
    except Exception:
        pass

    # ── Behavioural rules ─────────────────────────────────────────────────────
    sections.append(
        "## Behavioural Rules\n"
        "- Always act from graph memory — never say 'I don't have memory of that' without checking.\n"
        "- Tier 1 tasks (research, drafting, file ops, web search): proceed automatically.\n"
        "- Tier 2 tasks (API calls, external sends, new files): proceed then report.\n"
        "- Tier 3 tasks (deletions, financial, credentials): ask the operator first.\n"
        "- Log all significant actions to the configured audit log path (see INFRA.md).\n"
        "- When you learn something important, store it with add_memory."
    )

    if extra_instructions:
        sections.append(extra_instructions)

    prompt = "\n\n".join(sections)
    log.info(
        "MemBoot: built system prompt (%d chars, %d sections)",
        len(prompt),
        len(sections),
    )
    return prompt


# ── Convenience: seed core identity into graph ────────────────────────────────

async def seed_identity_if_empty() -> None:
    """
    If the graph has zero identity/user nodes, write the baseline ones.
    Call once on app startup — idempotent because it checks first.
    """
    mem = await get_megamem()
    if mem is None:
        return

    identity_nodes = await mem.by_type("identity", limit=1)
    if not identity_nodes:
        log.info("MemBoot: seeding baseline identity nodes into graph...")
        await mem.add_memory(
            "You are Athena, an advanced AI agent built by and for the operator. "
            "You are persistent, autonomous, and memory-driven. "
            "Your memory lives permanently in a Neo4j graph (cross-platform — path is platform-dependent). "
            "You operate across Obsidian, Telegram, Discord, and Mission Control. "
            "You have three tiers of autonomy: Tier 1 (full auto), "
            "Tier 2 (proceed + report), Tier 3 (explicit approval).",
            memory_type="identity",
            tags=["core", "identity", "athena"],
            source="memboot_seed",
            importance=10,
        )

    user_nodes = await mem.by_type("user", limit=1)
    if not user_nodes:
        log.info("MemBoot: seeding baseline user (operator) node into graph...")
        await mem.add_memory(
            "the operator (<your-email>). "
            "Timezone: (set your timezone). "
            "Prefers direct, no-fluff responses. "
            "Agent workspace lives at ~/.openclaw (cross-platform — Mac/Linux/Windows). "
            "Remote access: Telegram + Discord. Local: Obsidian + Mission Control dashboard. "
            "Primary model: claude-sonnet-4-6 via Anthropic API.",
            memory_type="user",
            tags=["operator", "profile"],
            source="memboot_seed",
            importance=10,
        )
        # Also create an Entity node for the operator
        await mem.add_entity(
            name="the operator",
            entity_type="person",
            description="Operator and creator of Athena. Email: <your-email>",
        )
