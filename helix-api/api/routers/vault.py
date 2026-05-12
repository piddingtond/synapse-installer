"""
Helix API — routers/vault.py
Direct vault management endpoints (outside of agentic tool use).

GET    /vault/notes            — list all notes
GET    /vault/notes/{path}     — read a note
PUT    /vault/notes/{path}     — write / create a note
DELETE /vault/notes/{path}     — delete a note
GET    /vault/search           — full-text search
GET    /vault/stats            — vault statistics
"""

from __future__ import annotations
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api.core.config import get_settings
from api.tools.vault_tools import (
    read_note, write_note, list_notes, search_notes, delete_note
)

def settings():
    return get_settings()

logger = logging.getLogger("helix.vault")
router = APIRouter()


# ─── GET /vault/notes ────────────────────────────────────────────────────────

@router.get("/notes")
async def list_vault_notes(
    folder:  str = Query("", description="Subfolder to list"),
    pattern: str = Query("*.md", description="Glob pattern"),
):
    result = await list_notes(folder=folder, pattern=pattern)
    # Filter out sentinel strings returned when folder is missing or empty
    notes = [
        n for n in result.splitlines()
        if n.strip()
        and not n.startswith("No files")
        and not n.startswith("Folder not found")
        and not n.startswith("Error")
    ]
    return {"notes": notes, "count": len(notes), "folder": folder or "root"}


# ─── GET /vault/notes/{path:path} ────────────────────────────────────────────

@router.get("/notes/{path:path}")
async def get_note(path: str):
    try:
        content = await read_note(path)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    if content.startswith("Note not found") or content.startswith("Error"):
        raise HTTPException(404, content)
    return {"path": path, "content": content, "length": len(content)}


# ─── PUT /vault/notes/{path:path} ────────────────────────────────────────────

class NoteWriteRequest(BaseModel):
    content: str
    append:  bool = False


@router.put("/notes/{path:path}")
async def put_note(path: str, req: NoteWriteRequest):
    try:
        result = await write_note(path=path, content=req.content, append=req.append)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    if result.startswith("Error"):
        raise HTTPException(500, result)
    return {"path": path, "result": result}


# ─── DELETE /vault/notes/{path:path} ─────────────────────────────────────────

@router.delete("/notes/{path:path}")
async def remove_note(path: str):
    try:
        result = await delete_note(path)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    if result.startswith("Note not found"):
        raise HTTPException(404, result)
    if result.startswith("Error"):
        raise HTTPException(500, result)
    return {"path": path, "deleted": True}


# ─── GET /vault/search ───────────────────────────────────────────────────────

@router.get("/search")
async def search_vault(
    q:           str = Query(..., description="Search query"),
    max_results: int = Query(10,  description="Max results"),
):
    result = await search_notes(query=q, max_results=max_results)
    return {"query": q, "result": result}


# ─── GET /vault/stats ────────────────────────────────────────────────────────

@router.get("/stats")
async def vault_stats():
    vault    = Path(get_settings().vault_path_abs)
    md_files = list(vault.rglob("*.md"))
    total_chars = 0
    for f in md_files:
        try:
            total_chars += len(f.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            pass

    folders = {str(f.parent.relative_to(vault)) for f in md_files}
    return {
        "vault_path":   str(vault),
        "note_count":   len(md_files),
        "folder_count": len(folders),
        "total_chars":  total_chars,
        "total_kb":     round(total_chars / 1024, 1),
    }
