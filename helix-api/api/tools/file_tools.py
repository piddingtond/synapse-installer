"""
Helix API — tools/file_tools.py
Analyse uploaded files (PDF, image, plain text) via Claude vision/document API.
"""

from __future__ import annotations
import base64
import logging
import mimetypes
import os
from pathlib import Path
from typing import Optional

from api.core.anthropic_client import get_client
from api.core.config import settings

logger = logging.getLogger("helix.tools.files")

SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
SUPPORTED_DOC_TYPES   = {"application/pdf"}
SUPPORTED_TEXT_TYPES  = {"text/plain", "text/markdown", "text/csv", "application/json"}


def _upload_dir() -> Path:
    p = Path(settings.upload_path_abs)
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_file_path(file_id: str) -> Optional[Path]:
    base = _upload_dir()
    for f in base.iterdir():
        if f.stem == file_id or f.name.startswith(file_id):
            return f
    return None


async def analyse_file(file_id: str, prompt: str = "Describe the contents of this file.") -> str:
    path = get_file_path(file_id)
    if not path or not path.exists():
        return f"File not found: {file_id}"

    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "application/octet-stream"
    client = get_client()

    try:
        # ── Image ────────────────────────────────────────────────────────────
        if mime in SUPPORTED_IMAGE_TYPES:
            data = base64.standard_b64encode(path.read_bytes()).decode()
            response = await client.messages.create(
                model      = settings.ANTHROPIC_MODEL,
                max_tokens = 1024,
                messages   = [{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}},
                        {"type": "text",  "text": prompt},
                    ],
                }],
            )
            return "".join(b.text for b in response.content if hasattr(b, "text"))

        # ── PDF ───────────────────────────────────────────────────────────────
        if mime in SUPPORTED_DOC_TYPES:
            data = base64.standard_b64encode(path.read_bytes()).decode()
            response = await client.messages.create(
                model      = settings.ANTHROPIC_MODEL,
                max_tokens = 2048,
                messages   = [{
                    "role": "user",
                    "content": [
                        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
                        {"type": "text",     "text": prompt},
                    ],
                }],
            )
            return "".join(b.text for b in response.content if hasattr(b, "text"))

        # ── Plain text ────────────────────────────────────────────────────────
        if mime in SUPPORTED_TEXT_TYPES or mime.startswith("text/"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            truncated = text[:40_000]   # stay within context limits
            response = await client.messages.create(
                model      = settings.ANTHROPIC_MODEL,
                max_tokens = 1024,
                messages   = [{
                    "role": "user",
                    "content": f"{prompt}\n\nFile contents:\n\n{truncated}",
                }],
            )
            return "".join(b.text for b in response.content if hasattr(b, "text"))

        return f"Unsupported file type: {mime}"

    except Exception as e:
        logger.exception("analyse_file failed for %s: %s", file_id, e)
        return f"Error analysing file: {e}"
