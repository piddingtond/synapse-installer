"""
api/tools/skill_tools.py
────────────────────────
Tools that let the agent read any specialist skill's SKILL.md or reference
documents on demand — without bloating the system prompt with 300k of content.

Tools
-----
  list_skills(filter)          — list all skills + their reference files
  read_skill(skill_name, ref)  — read a skill's SKILL.md or a reference doc

Anthropic schemas are in SKILL_TOOLS.
"""

from __future__ import annotations
import logging
from pathlib import Path

logger = logging.getLogger("helix.skill_tools")

# Locate skills root relative to this file
# api/tools/skill_tools.py → project root → skills/
_HERE        = Path(__file__).resolve().parent
_SKILLS_ROOT = _HERE.parent.parent / "skills"

# System skill dirs to hide from listing (they have their own endpoints)
_HIDDEN = {"vomega", "obsidian", "computer-use", "computer_use", "extra_skills", "_packages"}


def _get_skill_dir(slug: str) -> Path | None:
    """Return the skill directory if it exists and has a SKILL.md."""
    d = _SKILLS_ROOT / slug
    if d.is_dir() and (d / "SKILL.md").exists():
        return d
    return None


def _all_skill_slugs() -> list[str]:
    return sorted(
        d.name for d in _SKILLS_ROOT.iterdir()
        if d.is_dir()
        and d.name not in _HIDDEN
        and not d.name.startswith("_")
        and not d.name.startswith(".")
        and (d / "SKILL.md").exists()
    )


async def list_skills(filter: str = "") -> dict:
    """
    List all available specialist skills with their reference documents.

    Parameters
    ----------
    filter : str
        Optional substring filter on skill name.
    """
    slugs = _all_skill_slugs()
    result = []

    for slug in slugs:
        if filter and filter.lower() not in slug.lower():
            continue
        skill_dir = _SKILLS_ROOT / slug
        skill_md  = skill_dir / "SKILL.md"
        refs_dir  = skill_dir / "references"

        refs = []
        if refs_dir.exists():
            refs = sorted(p.stem for p in refs_dir.iterdir() if p.is_file())

        scripts = sorted(
            p.name for p in skill_dir.iterdir()
            if p.is_file() and p.suffix in {".py", ".sh"}
        )

        result.append({
            "slug":       slug,
            "skill_md":   f"skills/{slug}/SKILL.md",
            "references": refs,
            "scripts":    scripts,
        })

    return {
        "total":  len(result),
        "skills": result,
        "hint":   "Call read_skill(skill_name='<slug>') to load any skill's full instructions.",
    }


async def read_skill(skill_name: str, reference: str = "") -> dict:
    """
    Read a skill's SKILL.md or one of its reference documents.

    Parameters
    ----------
    skill_name : str
        Skill slug, e.g. 'github', 'researcher-agent', 'openclaw-adrev'.
        Call list_skills() to see all available slugs.
    reference : str
        Optional reference document name (without path or .md extension).
        e.g. 'pr-workflow' reads skills/github/references/pr-workflow.md.
        Leave empty to read the main SKILL.md.
    """
    skill_dir = _get_skill_dir(skill_name)
    if skill_dir is None:
        slugs = _all_skill_slugs()
        return {
            "status":  "error",
            "message": f"Skill '{skill_name}' not found. Available: {slugs}",
        }

    if reference:
        # Try exact filename first, then with .md extension
        refs_dir = skill_dir / "references"
        candidates = [
            refs_dir / reference,
            refs_dir / f"{reference}.md",
            skill_dir / reference,
            skill_dir / f"{reference}.md",
        ]
        target = next((p for p in candidates if p.exists()), None)
        if target is None:
            available = sorted(p.stem for p in refs_dir.iterdir()) if refs_dir.exists() else []
            return {
                "status":    "error",
                "message":   f"Reference '{reference}' not found in skill '{skill_name}'.",
                "available": available,
            }
        try:
            content = target.read_text(encoding="utf-8")
            return {
                "status":      "ok",
                "skill":       skill_name,
                "reference":   reference,
                "path":        str(target.relative_to(_SKILLS_ROOT.parent)),
                "content":     content,
                "length_chars": len(content),
            }
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
    else:
        # Return main SKILL.md
        skill_md = skill_dir / "SKILL.md"
        try:
            content = skill_md.read_text(encoding="utf-8")
            refs_dir = skill_dir / "references"
            refs = sorted(p.stem for p in refs_dir.iterdir()) if refs_dir.exists() else []
            return {
                "status":       "ok",
                "skill":        skill_name,
                "path":         f"skills/{skill_name}/SKILL.md",
                "content":      content,
                "length_chars": len(content),
                "references":   refs,
                "hint": (
                    f"To read a reference: read_skill(skill_name='{skill_name}', reference='<name>'). "
                    f"Available refs: {refs}"
                ) if refs else "No reference documents for this skill.",
            }
        except Exception as exc:
            return {"status": "error", "message": str(exc)}


# ─── Anthropic tool schemas ───────────────────────────────────────────────────

SKILL_TOOLS: list[dict] = [
    {
        "name": "list_skills",
        "description": (
            "List all available specialist skills with their reference documents and scripts. "
            "Use this to discover what skills are available and what reference docs each contains. "
            "Then call read_skill() to load a skill's full instructions before using it."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "filter": {
                    "type": "string",
                    "description": "Optional substring to filter skill names (e.g. 'openclaw', 'youtube').",
                    "default": "",
                },
            },
        },
    },
    {
        "name": "read_skill",
        "description": (
            "Read a specialist skill's full SKILL.md instructions or one of its reference documents. "
            "Always call this before using a skill — the full protocol is in the SKILL.md. "
            "For skills with reference docs (e.g. github, researcher-agent), call this again "
            "with a reference name to load detailed sub-protocols.\n\n"
            "Example: read_skill(skill_name='github') → full GitHub skill instructions\n"
            "Example: read_skill(skill_name='github', reference='pr-workflow') → PR workflow details\n"
            "Example: read_skill(skill_name='researcher-agent') → full research protocol"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "skill_name": {
                    "type": "string",
                    "description": (
                        "Skill slug. Examples: advanced-self-learning, de-ai-ify, "
                        "experiment-designer, github, humanizer, learn-claude-code, "
                        "openclaw-adrev, openclaw-dropshipping, openclaw-storefront, "
                        "openclaw-voice, researcher-agent, signup-flow-cro, telegram, "
                        "token-optimizer, transcriptapi, twitter-openclaw, x-twitter-growth, "
                        "youtube-auto-captions, youtube-transcript"
                    ),
                },
                "reference": {
                    "type": "string",
                    "description": (
                        "Optional reference document name (stem only, no path or .md). "
                        "Leave empty for the main SKILL.md. "
                        "Call list_skills() or read_skill(skill_name=X) to see available refs."
                    ),
                    "default": "",
                },
            },
            "required": ["skill_name"],
        },
    },
]
