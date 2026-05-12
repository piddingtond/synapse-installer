"""
Helix API — routers/agent.py
Streaming ReAct agent with full skill stack:
  • Obsidian vault tools (read/write notes, live API)
  • vOMEGA v20 multi-agent intelligence (6 specialist agents, full injection)
  • Computer-Use v20 desktop control (40 scripts, compact injection + tools)
  • Specialist Skills Library (19 skills, registry injection + read_skill tool)

Endpoints
---------
POST /agent/run             Stream a ReAct agentic run (SSE)
POST /agent/run/sync        Non-streaming agentic run
GET  /agent/tools           List all registered tools (grouped)
POST /agent/stop/{run_id}   Cancel an in-flight run
GET  /agent/runs            List active run IDs
GET  /agent/vomega          vOMEGA suite status
GET  /agent/computer-use    Computer-use skill status
GET  /agent/skills          Specialist skills library status

Tool groups
-----------
  core         — vault file reads/writes
  obsidian     — live Obsidian REST API
  web          — web search
  files        — uploaded-file analysis
  computer_use — virtual desktop control
  skills       — read/list specialist skills
"""

from __future__ import annotations
import json
import logging
from typing import List, Optional, Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.core.anthropic_client import (
    stream_agent, sse_error,
    create_run, stop_run, list_active_runs,
)
from api.core.config import settings
from api.tools.vault_tools import (
    read_note, write_note, list_notes, search_notes, delete_note
)
from api.tools.web_tools import web_search
from api.tools.file_tools import analyse_file

from skills.obsidian.obsidian_api_tools import (
    obsidian_status,
    read_obsidian_note,
    write_obsidian_note,
    append_obsidian_note,
    search_obsidian,
    list_obsidian_notes,
    create_daily_note,
    get_agent_context,
    update_agent_context,
    save_knowledge,
    open_task,
    close_task,
    query_obsidian_dataview,
    OBSIDIAN_TOOLS,
)
from skills.vomega import get_vomega_context, vomega_status as _vomega_status
from skills.computer_use import (
    get_computer_use_context,
    computer_use_status as _computer_use_status,
)
from skills.extra_skills import (
    get_extra_skills_registry,
    extra_skills_status as _extra_skills_status,
    EXTRA_SKILLS,
)
from api.tools.computer_use_tools import (
    computer_screenshot,
    computer_action,
    COMPUTER_USE_TOOLS,
)
from api.tools.skill_tools import (
    list_skills,
    read_skill,
    SKILL_TOOLS,
)

logger = logging.getLogger("helix.agent")
router = APIRouter()


# ─── Skill context blocks (loaded once at startup) ────────────────────────────

_VOMEGA_BLOCK        = get_vomega_context()
_COMPUTER_USE_BLOCK  = get_computer_use_context()
_EXTRA_SKILLS_BLOCK  = get_extra_skills_registry()

_vs = _vomega_status()
logger.info("vOMEGA: %d agents loaded", len(_vs["agents"]))

_cs = _computer_use_status()
if _cs.get("loaded"):
    logger.info("Computer-use: v%s, %d scripts", _cs["version"], _cs["script_count"])
else:
    logger.warning("Computer-use skill not loaded: %s", _cs.get("error"))

_es = _extra_skills_status()
logger.info(
    "Specialist skills: %d loaded, %d total chars",
    _es["skills_loaded"], _es["total_chars"],
)


# ─── Tool registry ────────────────────────────────────────────────────────────

_CORE_TOOLS: list = [
    {
        "name": "read_note",
        "description": "Read the content of an Obsidian note from the vault folder by its relative path.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path (e.g. Projects/MyNote.md)"}
            },
            "required": ["path"],
        },
        "group": "core",
    },
    {
        "name": "write_note",
        "description": "Write or overwrite an Obsidian note in the vault folder.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path":    {"type": "string"},
                "content": {"type": "string"},
                "append":  {"type": "boolean", "default": False},
            },
            "required": ["path", "content"],
        },
        "group": "core",
    },
    {
        "name": "list_notes",
        "description": "List notes in the vault folder.",
        "input_schema": {
            "type": "object",
            "properties": {
                "folder":  {"type": "string"},
                "pattern": {"type": "string"},
            },
        },
        "group": "core",
    },
    {
        "name": "search_notes",
        "description": "Full-text search across all notes in the vault folder.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query":       {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["query"],
        },
        "group": "core",
    },
    {
        "name": "delete_note",
        "description": "Delete a note from the vault folder.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "group": "core",
    },
    {
        "name": "web_search",
        "description": "Search the web for current information.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query":       {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["query"],
        },
        "group": "web",
    },
    {
        "name": "analyse_file",
        "description": "Analyse an uploaded file (PDF, image, text).",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string"},
                "prompt":  {"type": "string"},
            },
            "required": ["file_id"],
        },
        "group": "files",
    },
]

_OBSIDIAN_DEFS: list = [
    {"name": t["name"], "description": t["description"],
     "input_schema": t["input_schema"], "group": "obsidian"}
    for t in OBSIDIAN_TOOLS
]

_COMPUTER_USE_DEFS: list = [
    {**t, "group": "computer_use"} for t in COMPUTER_USE_TOOLS
]

_SKILL_DEFS: list = [
    {**t, "group": "skills"} for t in SKILL_TOOLS
]

TOOL_DEFINITIONS: list = (
    _CORE_TOOLS + _OBSIDIAN_DEFS + _COMPUTER_USE_DEFS + _SKILL_DEFS
)

TOOL_MAP: dict = {
    "read_note":           read_note,
    "write_note":          write_note,
    "list_notes":          list_notes,
    "search_notes":        search_notes,
    "delete_note":         delete_note,
    "web_search":          web_search,
    "analyse_file":        analyse_file,
    "computer_screenshot": computer_screenshot,
    "computer_action":     computer_action,
    "list_skills":         list_skills,
    "read_skill":          read_skill,
    **{t["name"]: t["fn"] for t in OBSIDIAN_TOOLS},
}


async def execute_tool(name: str, input_data: dict) -> Any:
    fn = TOOL_MAP.get(name)
    if not fn:
        return f"Unknown tool: {name}"
    try:
        return await fn(**input_data)
    except TypeError as exc:
        return f"Tool '{name}' called with wrong arguments: {exc}"
    except Exception as exc:
        logger.exception("Tool '%s' raised: %s", name, exc)
        return f"Tool error: {exc}"


# ─── Request models ───────────────────────────────────────────────────────────

class Message(BaseModel):
    role:    str
    content: str


class AgentRequest(BaseModel):
    messages:       List[Message]
    system:         Optional[str]       = None
    model:          Optional[str]       = None
    max_tokens:     Optional[int]       = None
    max_iterations: Optional[int]       = None
    tools:          Optional[List[str]] = None


# ─── System prompt ────────────────────────────────────────────────────────────

AGENT_SYSTEM = (
    "You are Helix, an intelligent assistant embedded in an Obsidian vault "
    "with full desktop control, a vOMEGA multi-agent intelligence suite, and a "
    "library of 19 specialist skills.\n\n"

    "## Core vault tools\n"
    "read_note, write_note, list_notes, search_notes, delete_note\n\n"

    "## Obsidian live tools (require Obsidian + Local REST API plugin)\n"
    "obsidian_status, read_obsidian_note, write_obsidian_note, append_obsidian_note,\n"
    "search_obsidian, list_obsidian_notes, get_agent_context, update_agent_context,\n"
    "create_daily_note, save_knowledge, open_task, close_task, query_obsidian_dataview\n\n"

    "## Skill library tools\n"
    "list_skills — list all 19 specialist skills and their reference documents\n"
    "read_skill  — load any skill's full SKILL.md or a specific reference doc\n"
    "**Always call read_skill() before using a specialist skill.**\n\n"

    "## Computer-use tools\n"
    "computer_screenshot — screenshot the virtual desktop\n"
    "computer_action     — run any of 40 desktop control scripts\n\n"

    "## Other tools\n"
    "web_search, analyse_file\n\n"

    "## Persistent memory\n"
    "Start of session: call get_agent_context.\n"
    "End of session: call create_daily_note + update_agent_context if needed.\n\n"

    "## Guidelines\n"
    "- Prefer Obsidian live tools when Obsidian is running; fall back to core vault tools.\n"
    "- For desktop GUI tasks, always start with computer_screenshot.\n"
    "- For specialist tasks (research, GitHub, e-commerce, etc.) call read_skill first.\n"
    "- Format responses in markdown.\n\n"

    + _VOMEGA_BLOCK
    + "\n\n"
    + _COMPUTER_USE_BLOCK
    + "\n\n"
    + _EXTRA_SKILLS_BLOCK
)


# ─── POST /agent/run ─────────────────────────────────────────────────────────

@router.post("/run")
async def agent_run(request: AgentRequest):
    """Stream a ReAct agentic run as Server-Sent Events."""
    active_tools = TOOL_DEFINITIONS
    if request.tools:
        active_tools = [t for t in TOOL_DEFINITIONS if t["name"] in request.tools]

    system   = request.system or AGENT_SYSTEM
    messages = [m.model_dump() for m in request.messages]
    run_id, stop_event = create_run()

    async def event_generator():
        import json as _json
        yield f"event: run_id\ndata: {_json.dumps({'run_id': run_id})}\n\n"
        try:
            async for chunk in stream_agent(
                messages=messages, tools=active_tools, tool_executor=execute_tool,
                system=system, model=request.model, max_tokens=request.max_tokens,
                max_iterations=request.max_iterations, run_id=run_id, stop_event=stop_event,
            ):
                yield chunk
        except Exception as exc:
            logger.exception("Agent stream error: %s", exc)
            yield sse_error(str(exc))

    return StreamingResponse(
        event_generator(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Run-Id": run_id},
    )


# ─── POST /agent/run/sync ─────────────────────────────────────────────────────

@router.post("/run/sync")
async def agent_run_sync(request: AgentRequest):
    """Non-streaming agent run."""
    active_tools = TOOL_DEFINITIONS
    if request.tools:
        active_tools = [t for t in TOOL_DEFINITIONS if t["name"] in request.tools]

    system   = request.system or AGENT_SYSTEM
    messages = [m.model_dump() for m in request.messages]
    run_id, stop_event = create_run()

    full_text = ""; steps = []; tool_calls = []; final_usage = {}

    async for chunk in stream_agent(
        messages=messages, tools=active_tools, tool_executor=execute_tool,
        system=system, model=request.model, max_tokens=request.max_tokens,
        max_iterations=request.max_iterations, run_id=run_id, stop_event=stop_event,
    ):
        try:
            lines     = chunk.strip().split("\n")
            event     = next((l[7:] for l in lines if l.startswith("event: ")), "")
            data_line = next((l[6:] for l in lines if l.startswith("data: ")), "{}")
            data      = json.loads(data_line)
            if event == "text_delta":   full_text += data.get("delta", "")
            elif event == "agent_step": steps.append(data)
            elif event == "tool_use":   tool_calls.append(data)
            elif event == "done":       final_usage = data.get("usage", {})
        except Exception:
            pass

    return {"run_id": run_id, "content": full_text, "steps": steps,
            "tool_calls": tool_calls, "usage": final_usage}


# ─── POST /agent/stop/{run_id} ────────────────────────────────────────────────

@router.post("/stop/{run_id}", tags=["agent"])
async def stop_agent_run(run_id: str):
    found = stop_run(run_id)
    if not found:
        raise HTTPException(404, f"No active run '{run_id}'.")
    return {"stopped": True, "run_id": run_id}


# ─── GET /agent/runs ──────────────────────────────────────────────────────────

@router.get("/runs", tags=["agent"])
async def list_runs():
    runs = list_active_runs()
    return {"active_runs": runs, "count": len(runs)}


# ─── GET /agent/tools ─────────────────────────────────────────────────────────

@router.get("/tools", tags=["agent"])
async def list_tools():
    groups: dict[str, list] = {}
    for t in TOOL_DEFINITIONS:
        g = t.get("group", "core")
        groups.setdefault(g, []).append({
            "name":        t["name"],
            "description": t["description"][:100],
        })
    return {"total": len(TOOL_DEFINITIONS), "groups": groups}


# ─── GET /agent/vomega ────────────────────────────────────────────────────────

@router.get("/vomega", tags=["agent"])
async def vomega_info():
    return {"suite": "vOMEGA v20", **_vomega_status()}


# ─── GET /agent/computer-use ──────────────────────────────────────────────────

@router.get("/computer-use", tags=["agent"])
async def computer_use_info():
    from api.tools.computer_use_tools import list_available_scripts
    return {"skill": "computer-use v20", **_computer_use_status(),
            "available_scripts": list_available_scripts()}


# ─── GET /agent/skills ────────────────────────────────────────────────────────

@router.get("/skills", tags=["agent"])
async def skills_info():
    """List all specialist skills in the library."""
    status = _extra_skills_status()
    return {
        "library":      "Specialist Skills Library",
        "total_skills": status["skills_loaded"],
        "total_chars":  status["total_chars"],
        "skills":       status["skills"],
    }
