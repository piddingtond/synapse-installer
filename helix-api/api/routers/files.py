"""
Helix API — routers/files.py
File upload, retrieval, and deletion.

POST   /files/upload        — upload a file, returns file_id
GET    /files/              — list uploaded files
GET    /files/{file_id}     — get file metadata
DELETE /files/{file_id}     — delete a file
POST   /files/{file_id}/analyse — analyse file with Claude
"""

from __future__ import annotations
import logging
import mimetypes
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api.core.config import settings
from api.tools.file_tools import get_file_path, analyse_file as _analyse_file

logger = logging.getLogger("helix.files")
router = APIRouter()


def _upload_dir() -> Path:
    p = Path(settings.upload_path_abs)
    p.mkdir(parents=True, exist_ok=True)
    return p


# ─── POST /files/upload ───────────────────────────────────────────────────────

@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    if file.size and file.size > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File too large (max {settings.MAX_UPLOAD_BYTES // 1024 // 1024} MB)")

    file_id   = str(uuid.uuid4())
    suffix    = Path(file.filename or "upload").suffix or ".bin"
    dest_name = f"{file_id}{suffix}"
    dest_path = _upload_dir() / dest_name

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large")

    dest_path.write_bytes(content)
    mime, _ = mimetypes.guess_type(dest_path.name)

    logger.info("Uploaded file %s → %s (%d bytes)", file.filename, dest_name, len(content))
    return {
        "file_id":   file_id,
        "filename":  file.filename,
        "size":      len(content),
        "mime_type": mime or "application/octet-stream",
        "path":      dest_name,
    }


# ─── GET /files/ ──────────────────────────────────────────────────────────────

@router.get("/")
async def list_files():
    files = []
    for p in sorted(_upload_dir().iterdir()):
        if p.is_file():
            mime, _ = mimetypes.guess_type(p.name)
            files.append({
                "file_id":   p.stem,
                "filename":  p.name,
                "size":      p.stat().st_size,
                "mime_type": mime or "application/octet-stream",
            })
    return {"files": files, "count": len(files)}


# ─── GET /files/{file_id} ────────────────────────────────────────────────────

@router.get("/{file_id}")
async def get_file_meta(file_id: str):
    path = get_file_path(file_id)
    if not path:
        raise HTTPException(404, f"File not found: {file_id}")
    mime, _ = mimetypes.guess_type(path.name)
    return {
        "file_id":   file_id,
        "filename":  path.name,
        "size":      path.stat().st_size,
        "mime_type": mime or "application/octet-stream",
    }


# ─── DELETE /files/{file_id} ─────────────────────────────────────────────────

@router.delete("/{file_id}")
async def delete_file(file_id: str):
    path = get_file_path(file_id)
    if not path:
        raise HTTPException(404, f"File not found: {file_id}")
    path.unlink()
    logger.info("Deleted file: %s", file_id)
    return {"deleted": True, "file_id": file_id}


# ─── POST /files/{file_id}/analyse ───────────────────────────────────────────

class AnalyseRequest(BaseModel):
    prompt: Optional[str] = "Describe the contents of this file in detail."


@router.post("/{file_id}/analyse")
async def analyse_file_endpoint(file_id: str, req: AnalyseRequest):
    path = get_file_path(file_id)
    if not path:
        raise HTTPException(404, f"File not found: {file_id}")
    result = await _analyse_file(file_id=file_id, prompt=req.prompt)
    return {"file_id": file_id, "result": result}
