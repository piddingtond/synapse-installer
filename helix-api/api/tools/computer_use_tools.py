"""
api/tools/computer_use_tools.py
───────────────────────────────
Python wrappers that execute the computer-use bash scripts as Anthropic agent tools.

Tools exposed
─────────────
  computer_screenshot  — take a full-screen screenshot (no args)
  computer_action      — run any of the 40 bash scripts with optional args

Tool schemas (Anthropic format) are in COMPUTER_USE_TOOLS list.

Usage in agent.py:
    from api.tools.computer_use_tools import (
        computer_screenshot, computer_action, COMPUTER_USE_TOOLS
    )
"""

from __future__ import annotations
import os
import sys
import subprocess
import logging
from pathlib import Path

logger = logging.getLogger("helix.computer_use.tools")

# Locate the scripts directory relative to this file
# api/tools/computer_use_tools.py → project root → scripts/computer-use/
_HERE        = Path(__file__).resolve().parent
_ROOT        = _HERE.parent.parent          # project root
_SCRIPTS_DIR = _ROOT / "scripts" / "computer-use"

# Allowed scripts — whitelist for safety (all 40 production scripts)
_ALLOWED_SCRIPTS = {
    # Core interaction
    "screenshot", "click", "drag", "type_text", "key", "hold_key",
    "scroll", "wait", "zoom",
    # Mouse
    "mouse_move", "mouse_down", "mouse_up", "cursor_position",
    # Clipboard
    "clipboard_get", "clipboard_set", "paste",
    # Window management
    "window_list", "window_focus", "window_close", "window_resize",
    "window_move", "window_maximize", "window_minimize",
    # Screen analysis
    "ocr_screen", "ocr_region", "find_text", "color_at",
    "screen_diff", "watch_change", "annotate",
    # Image matching
    "find_image", "click_image",
    # Process / app control
    "launch_app", "process_list", "process_kill", "resolution",
    # VNC
    "vnc_start", "vnc_stop",
}

# Environment for subprocess calls
# DISPLAY is only relevant on Linux (X11) — skip on Mac/Windows
_ENV = {**os.environ, **({"DISPLAY": ":99"} if sys.platform == "linux" else {})}

# Timeout for most actions (seconds)
_DEFAULT_TIMEOUT = 30
_SLOW_SCRIPTS    = {"ocr_screen", "ocr_region", "find_image", "click_image",
                    "watch_change", "screen_diff"}


def _resolve_script(name: str) -> Path | None:
    """Return the full path to a script, or None if not found/allowed."""
    if name not in _ALLOWED_SCRIPTS:
        return None
    script = _SCRIPTS_DIR / f"{name}.sh"
    return script if script.exists() else None


def _run_script(name: str, args: list[str] | None = None) -> dict:
    """
    Execute a bash script from the computer-use scripts directory.

    Returns a dict with:
      ok      — bool
      stdout  — str
      stderr  — str
      exit_code — int
    """
    script = _resolve_script(name)
    if script is None:
        msg = (
            f"Script '{name}' not found or not allowed. "
            f"Allowed: {sorted(_ALLOWED_SCRIPTS)}"
        )
        logger.warning(msg)
        return {"ok": False, "stdout": "", "stderr": msg, "exit_code": -1}

    cmd = ["bash", str(script)] + [str(a) for a in (args or [])]
    timeout = 60 if name in _SLOW_SCRIPTS else _DEFAULT_TIMEOUT

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_ENV,
        )
        ok = result.returncode == 0
        if not ok:
            logger.warning("Script %s exited %d: %s", name, result.returncode, result.stderr[:200])
        return {
            "ok":        ok,
            "stdout":    result.stdout,
            "stderr":    result.stderr,
            "exit_code": result.returncode,
        }
    except subprocess.TimeoutExpired:
        msg = f"Script '{name}' timed out after {timeout}s"
        logger.error(msg)
        return {"ok": False, "stdout": "", "stderr": msg, "exit_code": -1}
    except Exception as exc:
        msg = f"Failed to run script '{name}': {exc}"
        logger.error(msg)
        return {"ok": False, "stdout": "", "stderr": msg, "exit_code": -1}


# ─── Tool functions ───────────────────────────────────────────────────────────

async def computer_screenshot() -> dict:
    """
    Take a full-screen screenshot of the virtual desktop.

    Returns the screen state as a base64 PNG (stdout of screenshot.sh).
    Call this first to see the current state before any interaction.
    """
    result = _run_script("screenshot")
    if result["ok"] and result["stdout"].strip():
        return {
            "status":   "ok",
            "image_b64": result["stdout"].strip(),
            "message":  "Screenshot captured. Image is base64-encoded PNG.",
        }
    return {
        "status":  "error",
        "message": result["stderr"] or "screenshot.sh produced no output",
    }


async def computer_action(script: str, args: list | None = None) -> dict:
    """
    Run any computer-use action script.

    Parameters
    ----------
    script : str
        Script name without .sh extension.
        e.g. "click", "type_text", "ocr_screen", "window_list"
    args : list of str
        Arguments to pass to the script.
        e.g. ["512", "384", "left"] for click at (512, 384) left button

    Returns
    -------
    dict with status, output, and any errors.
    """
    if not script:
        return {"status": "error", "message": "script name is required"}

    result = _run_script(script, args or [])
    return {
        "status":    "ok" if result["ok"] else "error",
        "script":    script,
        "args":      args or [],
        "output":    result["stdout"],
        "error":     result["stderr"] if not result["ok"] else "",
        "exit_code": result["exit_code"],
    }


def list_available_scripts() -> list[str]:
    """Return list of all available computer-use scripts."""
    return sorted([
        name for name in _ALLOWED_SCRIPTS
        if (_SCRIPTS_DIR / f"{name}.sh").exists()
    ])


# ─── Anthropic tool schemas ───────────────────────────────────────────────────

COMPUTER_USE_TOOLS: list[dict] = [
    {
        "name": "computer_screenshot",
        "description": (
            "Take a full-screen screenshot of the virtual desktop (1024x768). "
            "Returns a base64 PNG of whatever is currently on screen. "
            "Always call this first to see the current state before clicking or typing. "
            "Call it again after each action to verify the result."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "computer_action",
        "description": (
            "Execute any computer-use action on the virtual desktop. "
            "Choose the script that matches the desired action and provide its arguments. "
            "\n\nCommon scripts and their args:"
            "\n  click x y [left|right|middle|double|triple]  — click at coordinates"
            "\n  type_text 'text'                              — type text"
            "\n  key 'ctrl+c' / 'Return' / 'alt+F4'           — press key combo"
            "\n  scroll up|down|left|right amount [x y]       — scroll"
            "\n  zoom x1 y1 x2 y2                             — cropped screenshot"
            "\n  mouse_move x y                               — move cursor"
            "\n  drag x1 y1 x2 y2                             — click-drag"
            "\n  clipboard_get                                 — read clipboard"
            "\n  clipboard_set 'text'                         — write clipboard"
            "\n  paste ['text']                               — Ctrl+V"
            "\n  window_list                                  — list windows"
            "\n  window_focus 'Title'                         — bring to front"
            "\n  window_close                                 — close active window"
            "\n  window_maximize                              — maximise window"
            "\n  ocr_screen                                   — read all text on screen"
            "\n  ocr_region x1 y1 x2 y2                      — read text in region"
            "\n  find_text 'text'                             — find text → coordinates"
            "\n  watch_change [timeout] [threshold]           — wait for screen change"
            "\n  launch_app chrome|terminal|files [args]      — open application"
            "\n  process_list [--gui/--filter name]           — list processes"
            "\n  process_kill 'name' / --pid N                — kill process"
            "\n  wait seconds                                 — pause then screenshot"
            "\n  color_at x y                                 — get pixel colour"
            "\n  annotate --text 'label' x y                  — annotate screenshot"
            "\n  vnc_start / vnc_stop                         — VNC services"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "script": {
                    "type": "string",
                    "description": (
                        "Script name without .sh extension. "
                        "Allowed: click, type_text, key, scroll, zoom, mouse_move, drag, "
                        "mouse_down, mouse_up, cursor_position, hold_key, wait, "
                        "clipboard_get, clipboard_set, paste, "
                        "window_list, window_focus, window_close, window_resize, "
                        "window_move, window_maximize, window_minimize, "
                        "ocr_screen, ocr_region, find_text, color_at, screen_diff, "
                        "watch_change, annotate, find_image, click_image, "
                        "launch_app, process_list, process_kill, resolution, "
                        "vnc_start, vnc_stop"
                    ),
                },
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Arguments for the script, all as strings. "
                        "e.g. ['512', '384', 'left'] for click at (512,384)."
                    ),
                    "default": [],
                },
            },
            "required": ["script"],
        },
    },
]
