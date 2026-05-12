"""
Helix API — tools/vault_tools.py
Standalone async vault CRUD functions used by the API routers and agent.
"""

from __future__ import annotations
import logging
import re
from pathlib import Path
from typing import Optional

from api.core.config import get_settings

logger = logging.getLogger("helix.tools.vault")


# ─── Path helpers ─────────────────────────────────────────────────────────────

def _vault() -> Path:
    """Always resolve the vault path fresh — safe with test monkeypatching."""
    return Path(get_settings().vault_path_abs)


def _safe(rel: str) -> Path:
    """Resolve a relative note path inside the vault, blocking path traversal.

    Raises PermissionError if the resolved path escapes the vault directory.
    """
    vault = _vault()
    # Resolve without following symlinks to catch traversal early
    target = (vault / rel).resolve()
    vault_resolved = vault.resolve()
    if not str(target).startswith(str(vault_resolved) + "/") and target != vault_resolved:
        raise PermissionError(f"Path traversal blocked: {rel!r} resolves outside vault")
    return target


# ─── Tool functions ───────────────────────────────────────────────────────────

async def read_note(path: str) -> str:
    """Read the content of an Obsidian note by its relative path.

    Raises PermissionError on path traversal attempts.
    Returns a descriptive string on other errors.
    """
    target = _safe(path)   # may raise PermissionError — callers decide how to handle
    if not target.exists():
        return f"Note not found: {path}"
    try:
        return target.read_text(encoding="utf-8")
    except Exception as e:
        logger.exception("read_note failed for %s: %s", path, e)
        return f"Error reading note: {e}"


async def write_note(path: str, content: str, append: bool = False) -> str:
    """Write or overwrite an Obsidian note. Creates the note and parent dirs if needed.

    Raises PermissionError on path traversal attempts.
    """
    target = _safe(path)   # may raise PermissionError
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with target.open(mode, encoding="utf-8") as f:
            f.write(content)
        action = "Appended to" if append else "Wrote"
        return f"{action}: {path}"
    except PermissionError:
        raise
    except Exception as e:
        logger.exception("write_note failed for %s: %s", path, e)
        return f"Error writing note: {e}"


async def list_notes(folder: str = "", pattern: str = "*.md") -> str:
    """List notes in the vault, optionally filtered by subfolder and glob pattern."""
    try:
        vault = _vault()
        if folder:
            base = (vault / folder).resolve()
            if not base.exists():
                return "No files found."
        else:
            base = vault
        files = sorted(
            str(p.relative_to(vault))
            for p in base.rglob(pattern)
            if p.is_file()
        )
        return "\n".join(files) if files else "No files found."
    except Exception as e:
        logger.exception("list_notes failed: %s", e)
        return f"Error listing notes: {e}"


async def search_notes(query: str, max_results: int = 10) -> str:
    """Full-text search across all markdown notes in the vault."""
    try:
        vault = _vault()
        rx = re.compile(re.escape(query), re.IGNORECASE)
        hits: list[str] = []

        for p in vault.rglob("*.md"):
            if not p.is_file():
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    rel = str(p.relative_to(vault))
                    hits.append(f"[{rel}:{i}] {line.strip()[:200]}")
                    break
            if len(hits) >= max_results:
                break

        return "\n".join(hits) if hits else f"No results for: {query}"
    except Exception as e:
        logger.exception("search_notes failed: %s", e)
        return f"Error searching notes: {e}"


async def delete_note(path: str) -> str:
    """Delete a note from the vault.

    Raises PermissionError on path traversal attempts.
    """
    target = _safe(path)   # may raise PermissionError
    if not target.exists():
        return f"Note not found: {path}"
    try:
        target.unlink()
        return f"Deleted: {path}"
    except PermissionError:
        raise
    except Exception as e:
        logger.exception("delete_note failed for %s: %s", path, e)
        return f"Error deleting note: {e}"
