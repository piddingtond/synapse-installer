"""
build_synapse_viewer.py — Generate a single-file HTML viewer of a Synapse workspace.

Walks <root>/memory/, parses every .md frontmatter, loads relationships.json,
and (optionally) merges in the full Neo4j export backup so historical nodes not
yet promoted to Helix are still visible.

  - Stats panel (counts by type, decay, top tags)
  - Filterable, searchable card grid
  - Click any card -> modal with full frontmatter + body excerpt
  - Network tab: episodic edges as a force-directed graph
  - All inline; works offline once vis-network is cached
"""
from __future__ import annotations
import argparse
import json
import os
import re
import sys
from collections import Counter
from html import escape
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Need PyYAML. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)


_FM_RE = re.compile(r"^---\n(.*?)\n---\s*?\n(.*)", re.DOTALL)

# Default backup location (auto-detected if not passed via --backup)
_DEFAULT_BACKUP = Path(os.environ.get("WORKSPACE_ROOT", "~/.openclaw/workspace")) / "helix-backups" / "neo4j-export.json"

# Neo4j Memory node "type" values that map to Helix types
_NEO4J_TYPE_MAP = {
    "identity": "concept",
    "session":  "event",
    "project":  "project",
    "reference": "reference",
    "feedback": "feedback",
    "concept":  "concept",
}


def parse_md(path: Path, root: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = _FM_RE.match(text)
    if not m:
        return {
            "slug": path.stem,
            "name": path.stem,
            "description": "(no frontmatter)",
            "type": path.parent.name.rstrip("s") or "unknown",
            "decay": "unknown",
            "tags": [],
            "body_excerpt": text[:400],
            "rel_path": str(path.relative_to(root)).replace("\\", "/"),
        }
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None
    body = m.group(2).strip()
    return {
        "slug": path.stem,
        "name": str(fm.get("name", path.stem)),
        "description": str(fm.get("description", "")),
        "type": str(fm.get("type", path.parent.name.rstrip("s"))),
        "decay": str(fm.get("decay", "medium")),
        "tags": [str(t) for t in (fm.get("tags") or []) if isinstance(t, str)][:10],
        "body_excerpt": body[:400],
        "rel_path": str(path.relative_to(root)).replace("\\", "/"),
        "neo4j_id": fm.get("neo4j_id"),
    }


def load_skills(root: Path) -> list:
    """Scan Synapse brain regions and active operating skills."""
    skills = []
    # Brain regions — always loaded
    brain_dir = root / "skills"
    if brain_dir.exists():
        for skill_dir in sorted(brain_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            desc = ""
            if skill_md.exists():
                try:
                    text = skill_md.read_text(encoding="utf-8", errors="replace")
                    m = _FM_RE.match(text)
                    if m:
                        fm = yaml.safe_load(m.group(1)) or {}
                        desc = str(fm.get("description", ""))
                except Exception:
                    pass
            skills.append({
                "slug":     "skill_" + skill_dir.name.replace("-", "_"),
                "name":     skill_dir.name,
                "role":     "brain_region",
                "location": str(skill_dir),
                "description": desc or f"Brain region: {skill_dir.name}",
            })

    # Active operating skills from the operator-configured skills directory
    ops_active = ["web-stack-coding", "code-masterclass"]
    ops_dir = Path(os.environ.get("WORKSPACE_ROOT", "~/.openclaw/workspace")) / "skills"
    if ops_dir.exists():
        for name in ops_active:
            skill_dir = ops_dir / name
            if skill_dir.exists():
                desc = ""
                skill_md = skill_dir / "SKILL.md"
                if skill_md.exists():
                    try:
                        text = skill_md.read_text(encoding="utf-8", errors="replace")
                        m = _FM_RE.match(text)
                        if m:
                            fm = yaml.safe_load(m.group(1)) or {}
                            desc = str(fm.get("description", ""))[:200]
                    except Exception:
                        pass
                skills.append({
                    "slug":     "skill_" + name.replace("-", "_"),
                    "name":     name,
                    "role":     "operating_skill",
                    "location": str(skill_dir),
                    "description": desc or f"Operating skill: {name}",
                })

    print(f"  Skills: {len(skills)} ({sum(1 for s in skills if s['role']=='brain_region')} brain, {sum(1 for s in skills if s['role']=='operating_skill')} ops)")
    return skills


def load_backup_nodes(backup_path: Path, existing_slugs: set) -> tuple[list, list]:
    """Load nodes + edges from Neo4j export backup, skipping already-present slugs."""
    if not backup_path.exists():
        print(f"  [backup] not found: {backup_path} — skipping")
        return [], []

    print(f"  [backup] loading {backup_path.name} …")
    raw = json.loads(backup_path.read_text(encoding="utf-8"))
    backup_nodes_raw = raw.get("nodes", [])
    backup_rels_raw  = raw.get("relationships", [])

    # Build integer-id → slug map so we can resolve backup edges
    id_to_slug: dict[int, str] = {}
    new_memories: list[dict] = []
    seen_slugs = set(existing_slugs)

    for n in backup_nodes_raw:
        nid    = n.get("_id")
        labels = n.get("_labels") or ["Memory"]

        # Determine slug
        slug = n.get("id")  # Memory nodes have a stable "id" field
        if not slug:
            # Entity/Agent/Project/etc. — derive from name or fall back to neo4j_<id>
            name_val = n.get("name") or ""
            slug = re.sub(r"[^a-z0-9]+", "_", name_val.lower()).strip("_") or f"neo4j_{nid}"
        id_to_slug[nid] = slug

        if slug in seen_slugs:
            continue  # already in Helix — skip
        seen_slugs.add(slug)

        # Determine display type
        label    = labels[0] if labels else "Memory"
        neo_type = n.get("type", "")
        mem_type = _NEO4J_TYPE_MAP.get(neo_type, label.lower())

        # Content: Memory nodes have "content"; others have "description"
        content = str(n.get("content") or n.get("description") or "")
        name    = str(n.get("name") or content[:60] or slug)

        # Tags
        raw_tags = n.get("tags") or []
        tags = [str(t) for t in raw_tags if isinstance(t, (str, int))][:10]

        new_memories.append({
            "slug":         slug,
            "name":         name[:120],
            "description":  str(n.get("description") or content[:120]),
            "type":         mem_type,
            "decay":        "medium",
            "tags":         tags,
            "body_excerpt": content[:400],
            "rel_path":     "backup/neo4j",
            "neo4j_id":     str(nid),
            "source":       n.get("source", ""),
            "date":         str(n.get("date") or n.get("created") or ""),
        })

    # Convert backup edges to Helix edge format
    new_edges: list[dict] = []
    for r in backup_rels_raw:
        src_slug = id_to_slug.get(r.get("_src"))
        tgt_slug = id_to_slug.get(r.get("_dst"))
        if src_slug and tgt_slug:
            new_edges.append({"from": src_slug, "to": tgt_slug, "type": r.get("_type", "RELATES_TO")})

    print(f"  [backup] added {len(new_memories)} new nodes, {len(new_edges)} edges")
    return new_memories, new_edges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root",   required=True, help="Synapse workspace root")
    ap.add_argument("--output", required=True, help="Output HTML path")
    ap.add_argument("--backup", default=None,  help="Path to neo4j-export.json (auto-detected if omitted)")
    ap.add_argument("--no-backup", action="store_true", help="Skip backup merge")
    args = ap.parse_args()

    root = Path(args.root)
    md_files = list((root / "memory").rglob("*.md"))
    print(f"[build_synapse_viewer] scanning {len(md_files)} .md files")

    memories = []
    skipped = 0
    for p in md_files:
        m = parse_md(p, root)
        if m:
            memories.append(m)
        else:
            skipped += 1
    print(f"  Parsed: {len(memories)}, skipped: {skipped}")

    # Merge Neo4j backup nodes (those not already in Helix)
    if not args.no_backup:
        backup_path = Path(args.backup) if args.backup else _DEFAULT_BACKUP
        existing_slugs = {m["slug"] for m in memories}
        backup_mems, backup_edges = load_backup_nodes(backup_path, existing_slugs)
        memories.extend(backup_mems)
    else:
        backup_edges = []

    # Load relationships (helix curated edges)
    rel_path = root / "memory" / "relationships.json"
    helix_edges = []
    if rel_path.exists():
        try:
            rel_data = json.loads(rel_path.read_text(encoding="utf-8"))
            helix_edges = rel_data.get("edges", [])
        except json.JSONDecodeError:
            print(f"  WARNING: relationships.json failed to parse")
    print(f"  Edges: {len(helix_edges)} helix + {len(backup_edges)} backup")

    # Load skills
    skills = load_skills(root)

    # Load dream products (wake-briefs) + heartbeat
    dreams_dir = root / "dreams"
    wake_briefs = []
    if dreams_dir.exists():
        for jf in sorted(dreams_dir.glob("wake-brief-*.json"), reverse=True):
            try:
                wb = json.loads(jf.read_text(encoding="utf-8"))
                wb["_filename"] = jf.name
                wb["_mtime"] = jf.stat().st_mtime
                wake_briefs.append(wb)
            except (json.JSONDecodeError, OSError):
                continue
    print(f"  Wake-briefs: {len(wake_briefs)}")

    heartbeat = None
    for hb_candidate in (root / "heartbeat.json", root / "memory" / "heartbeat.json"):
        if hb_candidate.exists():
            try:
                heartbeat = json.loads(hb_candidate.read_text(encoding="utf-8"))
                break
            except json.JSONDecodeError:
                pass

    # Compute stats
    type_counts = Counter(m["type"] for m in memories)
    decay_counts = Counter(m["decay"] for m in memories)
    tag_counts = Counter(t for m in memories for t in m["tags"])
    top_tags = tag_counts.most_common(30)

    all_edges = helix_edges + backup_edges
    payload = {
        "memories":     memories,
        "edges":        all_edges,        # kept for backward compat
        "helix_edges":  helix_edges,      # curated Helix relationships only
        "backup_edges": backup_edges,     # historical Neo4j MENTIONS edges
        "skills":       skills,
        "wake_briefs":  wake_briefs,
        "heartbeat":    heartbeat,
        "stats": {
            "total":             len(memories),
            "by_type":           dict(type_counts),
            "by_decay":          dict(decay_counts),
            "top_tags":          top_tags,
            "edge_count":        len(all_edges),
            "helix_edge_count":  len(helix_edges),
            "backup_edge_count": len(backup_edges),
            "skill_count":       len(skills),
            "wake_brief_count":  len(wake_briefs),
            "root":              str(root),
        },
    }
    payload_json = json.dumps(payload, ensure_ascii=False)
    # Prevent </script> in content from terminating the script block
    payload_json = payload_json.replace("</", "<\\/")

    html = HTML_TEMPLATE.replace("__PAYLOAD__", payload_json)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    size_kb = out.stat().st_size / 1024
    print(f"  Wrote {out} ({size_kb:.0f} KB)")


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Synapse Viewer</title>
<script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
<style>
  :root {
    --bg:       #111111;
    --bg2:      #191919;
    --bg3:      #242424;
    --border:   #2e2e2e;
    --text:     #dcddde;
    --muted:    #6e7070;
    --accent:   #7c3aed;
    --accent2:  #a78bfa;
    --cyan:     #00d9a6;
    --orange:   #f59e0b;
    --blue:     #60a5fa;
    --green:    #4ade80;
    --purple:   #c084fc;
    --red:      #f87171;
    --yellow:   #fbbf24;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); font-size: 14px; }

  /* Header */
  header { background: var(--bg2); padding: 10px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 20px; }
  header h1 { margin: 0; font-size: 16px; font-weight: 600; color: var(--accent2); letter-spacing: 0.02em; }
  header .stats { display: flex; gap: 18px; font-size: 12px; color: var(--muted); }
  header .stats b { color: var(--accent2); font-weight: 600; }

  /* Nav */
  nav { background: var(--bg2); border-bottom: 1px solid var(--border); padding: 0 20px; display: flex; gap: 2px; }
  nav button { background: none; border: none; color: var(--muted); padding: 10px 16px; cursor: pointer; font-size: 13px; border-bottom: 2px solid transparent; transition: color 0.15s; }
  nav button:hover { color: var(--text); }
  nav button.active { color: var(--accent2); border-bottom-color: var(--accent); }

  main { padding: 20px; }
  .panel { display: none; }
  .panel.active { display: block; }

  /* Browse */
  .toolbar { display: flex; gap: 10px; margin-bottom: 14px; flex-wrap: wrap; align-items: center; }
  .toolbar input[type=search] { background: var(--bg3); border: 1px solid var(--border); color: var(--text); padding: 7px 12px; border-radius: 6px; min-width: 260px; font-size: 13px; outline: none; }
  .toolbar input[type=search]:focus { border-color: var(--accent); }
  .toolbar select { background: var(--bg3); border: 1px solid var(--border); color: var(--text); padding: 7px 12px; border-radius: 6px; font-size: 13px; }
  .toolbar .count { color: var(--muted); margin-left: auto; font-size: 12px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 10px; }
  .card { background: var(--bg2); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; cursor: pointer; transition: border-color 0.15s, background 0.15s; overflow: hidden; }
  .card:hover { border-color: var(--accent); background: var(--bg3); }
  .card-name { font-weight: 600; color: var(--text); margin-bottom: 5px; line-height: 1.3; word-break: break-word; font-size: 13px; }
  .card-desc { color: var(--muted); font-size: 12px; margin-bottom: 9px; line-height: 1.4; max-height: 54px; overflow: hidden; }
  .card-meta { display: flex; gap: 5px; flex-wrap: wrap; font-size: 11px; }
  .badge { padding: 1px 7px; border-radius: 10px; font-weight: 500; }
  .badge.type-concept   { background: #7c3aed22; color: var(--accent2); border: 1px solid #7c3aed44; }
  .badge.type-event     { background: #60a5fa22; color: var(--blue);    border: 1px solid #60a5fa44; }
  .badge.type-project   { background: #4ade8022; color: var(--green);   border: 1px solid #4ade8044; }
  .badge.type-reference { background: #f59e0b22; color: var(--orange);  border: 1px solid #f59e0b44; }
  .badge.type-feedback  { background: #f8717122; color: var(--red);     border: 1px solid #f8717144; }
  .badge.type-memory    { background: #6e707022; color: var(--muted);   border: 1px solid #6e707044; }
  .badge.type-unknown   { background: #6e707022; color: var(--muted);   border: 1px solid #6e707044; }
  .badge.decay-slow, .badge.decay-medium, .badge.decay-fast { background: var(--bg3); color: var(--muted); border: 1px solid var(--border); }
  .badge.tag { background: var(--bg3); color: var(--muted); }

  /* Stats */
  .stat-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 20px; }
  .stat-card { background: var(--bg2); border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; }
  .stat-card .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; }
  .stat-card .value { font-size: 26px; font-weight: 700; margin-top: 4px; color: var(--accent2); }
  .bar-row { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; font-size: 12px; }
  .bar-row .name { width: 130px; color: var(--text); }
  .bar-row .bar  { flex: 1; height: 14px; background: var(--bg3); border-radius: 3px; overflow: hidden; }
  .bar-row .bar > div { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); }
  .bar-row .count { width: 46px; text-align: right; color: var(--muted); }

  /* Graph panel */
  #network {
    height: calc(100vh - 230px);
    background: #0d0d0f;
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
  }
  .graph-toolbar { display: flex; gap: 7px; margin-bottom: 10px; flex-wrap: wrap; align-items: center; }
  .graph-btn { background: var(--bg3); border: 1px solid var(--border); color: var(--muted); padding: 4px 11px; border-radius: 20px; font-size: 11px; cursor: pointer; transition: all 0.15s; }
  .graph-btn:hover { border-color: var(--accent2); color: var(--text); }
  .graph-btn.active { background: var(--accent); border-color: var(--accent); color: #fff; }
  .graph-legend { display: flex; gap: 12px; margin-left: auto; flex-wrap: wrap; }
  .graph-legend-item { display: flex; align-items: center; gap: 4px; font-size: 11px; color: var(--muted); }
  .graph-legend-dot { width: 8px; height: 8px; border-radius: 50%; }

  /* Dreams */
  .heartbeat { background: var(--bg2); border: 1px solid var(--border); border-radius: 8px; padding: 12px 16px; margin-bottom: 14px; display: flex; gap: 20px; flex-wrap: wrap; align-items: center; }
  .heartbeat .label { color: #8b949e; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; margin-right: 4px; }
  .heartbeat .health-GREEN { color: #7ee787; font-weight: 600; }
  .heartbeat .health-AMBER { color: #f0d27d; font-weight: 600; }
  .heartbeat .health-RED   { color: #ff7b72; font-weight: 600; }
  .control-card { background: #0d1117; border: 1px dashed #30363d; border-radius: 6px; padding: 14px 18px; margin-bottom: 24px; }
  .control-card h3 { margin: 0 0 8px; font-size: 14px; color: #c9d1d9; }
  .control-card .cmd { background: #161b22; border: 1px solid #30363d; border-radius: 4px; padding: 8px 12px; font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px; color: #c9d1d9; word-break: break-all; margin: 8px 0; }
  .control-card button { background: #1f6feb; border: none; color: white; padding: 7px 14px; border-radius: 5px; font-size: 13px; cursor: pointer; margin-right: 8px; }
  .control-card button:hover { background: #388bfd; }
  .control-card button.secondary { background: #21262d; color: #c9d1d9; border: 1px solid #30363d; }
  .control-card .toast { display: inline-block; color: #7ee787; font-size: 12px; margin-left: 8px; opacity: 0; transition: opacity 0.2s; }
  .control-card .toast.show { opacity: 1; }
  .dream-card { background: #161b22; border: 1px solid #30363d; border-radius: 6px; padding: 14px 18px; margin-bottom: 10px; cursor: pointer; transition: border-color 0.15s; }
  .dream-card:hover { border-color: #d2a8ff; }
  .dream-card .top { display: flex; gap: 12px; align-items: baseline; margin-bottom: 6px; }
  .dream-card .date { color: #d2a8ff; font-weight: 600; font-size: 14px; }
  .dream-card .badge.latest { background: #d2a8ff33; color: #d2a8ff; font-size: 10px; }
  .dream-card .headline { color: #c9d1d9; flex: 1; font-size: 13px; }
  .dream-card .meta-row { display: flex; gap: 10px; font-size: 12px; color: #8b949e; flex-wrap: wrap; }
  .dream-card .meta-row b { color: #c9d1d9; }
  .dream-empty { color: #8b949e; padding: 24px; text-align: center; background: #161b22; border: 1px dashed #30363d; border-radius: 6px; }

  /* Dreams panel extra */
  .control-card { background: var(--bg3); border: 1px dashed var(--border); border-radius: 8px; padding: 14px 16px; margin-bottom: 20px; }
  .control-card h3 { margin: 0 0 8px; font-size: 13px; color: var(--text); }
  .control-card .cmd { background: var(--bg2); border: 1px solid var(--border); border-radius: 4px; padding: 8px 12px; font-family: 'Cascadia Code','Consolas',monospace; font-size: 12px; color: var(--text); word-break: break-all; margin: 8px 0; }
  .control-card button { background: var(--accent); border: none; color: white; padding: 6px 14px; border-radius: 5px; font-size: 12px; cursor: pointer; margin-right: 8px; }
  .control-card button:hover { background: var(--accent2); }
  .control-card button.secondary { background: var(--bg3); color: var(--text); border: 1px solid var(--border); }
  .control-card .toast { display: inline-block; color: var(--green); font-size: 12px; margin-left: 8px; opacity: 0; transition: opacity 0.2s; }
  .control-card .toast.show { opacity: 1; }
  .dream-card { background: var(--bg2); border: 1px solid var(--border); border-radius: 8px; padding: 12px 16px; margin-bottom: 8px; cursor: pointer; transition: border-color 0.15s; }
  .dream-card:hover { border-color: var(--accent2); }
  .dream-card .top { display: flex; gap: 10px; align-items: baseline; margin-bottom: 5px; }
  .dream-card .date { color: var(--accent2); font-weight: 600; font-size: 13px; }
  .dream-card .badge.latest { background: #7c3aed33; color: var(--accent2); font-size: 10px; }
  .dream-card .headline { color: var(--text); flex: 1; font-size: 12px; }
  .dream-card .meta-row { display: flex; gap: 10px; font-size: 11px; color: var(--muted); flex-wrap: wrap; }
  .dream-card .meta-row b { color: var(--text); }
  .dream-empty { color: var(--muted); padding: 24px; text-align: center; background: var(--bg2); border: 1px dashed var(--border); border-radius: 8px; }
  .heartbeat .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; margin-right: 4px; }
  .heartbeat .health-GREEN { color: var(--green); font-weight: 600; }
  .heartbeat .health-AMBER { color: var(--yellow); font-weight: 600; }
  .heartbeat .health-RED   { color: var(--red);   font-weight: 600; }

  /* Modal */
  .modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.75); display: none; align-items: center; justify-content: center; z-index: 100; padding: 20px; }
  .modal-bg.show { display: flex; }
  .modal { background: var(--bg2); border: 1px solid var(--border); border-radius: 10px; max-width: 800px; width: 100%; max-height: 90vh; overflow-y: auto; padding: 22px; }
  .modal h2 { margin: 0 0 10px; font-size: 17px; word-break: break-word; color: var(--text); }
  .modal .meta-row { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 14px; }
  .modal .desc { color: var(--muted); margin-bottom: 14px; line-height: 1.5; word-break: break-word; }
  .modal .body { background: var(--bg); padding: 12px; border-radius: 6px; font-family: 'Cascadia Code','Consolas',monospace; font-size: 12px; line-height: 1.5; white-space: pre-wrap; word-break: break-word; max-height: 400px; overflow-y: auto; border: 1px solid var(--border); color: var(--text); }
  .modal .path { font-size: 11px; color: var(--muted); margin-top: 10px; font-family: monospace; }
  .modal .neighbors { margin-top: 12px; }
  .modal .neighbors h3 { font-size: 12px; color: var(--muted); margin: 0 0 6px; text-transform: uppercase; letter-spacing: 0.5px; }
  .modal .neighbors a { color: var(--accent2); text-decoration: none; cursor: pointer; }
  .modal .neighbors a:hover { text-decoration: underline; }

  footer { text-align: center; color: var(--muted); padding: 14px; font-size: 11px; }
</style>
</head>
<body>
<header>
  <h1>⬡ Synapse</h1>
  <div class="stats">
    <span><b id="totalCount">0</b> memories</span>
    <span><b id="edgeCount">0</b> edges</span>
    <span><b id="skillCountHdr">0</b> skills</span>
    <span id="rootPath" style="display:none"></span>
  </div>
</header>
<nav>
  <button class="tab active" data-panel="browse">Browse</button>
  <button class="tab" data-panel="stats">Stats</button>
  <button class="tab" data-panel="graph">Graph</button>
  <button class="tab" data-panel="dreams">Dreams</button>
</nav>
<main>
  <div class="panel active" id="panel-browse">
    <div class="toolbar">
      <input type="search" id="searchBox" placeholder="Search memories…">
      <select id="typeFilter"><option value="">All types</option></select>
      <select id="decayFilter"><option value="">All decay</option></select>
      <span class="count" id="resultCount"></span>
    </div>
    <div class="grid" id="grid"></div>
  </div>

  <div class="panel" id="panel-stats">
    <div class="stat-row" id="statCards"></div>
    <h3 style="color:var(--text); margin: 20px 0 10px; font-size:13px; text-transform:uppercase; letter-spacing:0.5px; color:var(--muted)">By type</h3>
    <div id="typeChart"></div>
    <h3 style="color:var(--text); margin: 20px 0 10px; font-size:13px; text-transform:uppercase; letter-spacing:0.5px; color:var(--muted)">By decay class</h3>
    <div id="decayChart"></div>
    <h3 style="color:var(--text); margin: 20px 0 10px; font-size:13px; text-transform:uppercase; letter-spacing:0.5px; color:var(--muted)">Top 30 tags</h3>
    <div id="tagChart"></div>
  </div>

  <div class="panel" id="panel-graph">
    <div class="graph-toolbar">
      <button class="graph-btn active" id="btnHelixEdges" onclick="setEdgeMode('helix')">Curated edges</button>
      <button class="graph-btn" id="btnAllEdges" onclick="setEdgeMode('all')">All edges</button>
      <button class="graph-btn active" id="btnShowSkills" onclick="toggleSkills()">Skills</button>
      <button class="graph-btn active" id="btnShowSessions" onclick="toggleSessions()">Sessions</button>
      <div class="graph-legend">
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#7ee787"></div>Project</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#79c0ff"></div>Concept</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#d2a8ff"></div>Event</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#00d9a6"></div>Brain region</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#ff9f40"></div>Operating skill</div>
      </div>
    </div>
    <div id="network"></div>
  </div>

  <div class="panel" id="panel-dreams">
    <div id="dreamsHeartbeat"></div>
    <div id="dreamsControl"></div>
    <h3 style="color:#c9d1d9; margin: 24px 0 12px;">Wake-briefs</h3>
    <div id="dreamsList"></div>
  </div>
</main>

<div class="modal-bg" id="modalBg" onclick="closeModalIfBg(event)">
  <div class="modal" id="modal"></div>
</div>

<footer>Generated from Synapse workspace · static HTML, no backend</footer>

<script>
const DATA = __PAYLOAD__;
const memoryBySlug = Object.fromEntries(DATA.memories.map(m => [m.slug, m]));

// --- Header stats ---
document.getElementById('totalCount').textContent = DATA.stats.total.toLocaleString();
document.getElementById('edgeCount').textContent = (DATA.stats.helix_edge_count||DATA.stats.edge_count||0).toLocaleString();
document.getElementById('skillCountHdr').textContent = (DATA.stats.skill_count||0);

// --- Tab switching ---
document.querySelectorAll('nav button').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('panel-' + btn.dataset.panel).classList.add('active');
    if (btn.dataset.panel === 'graph') initGraph();
  };
});

// --- Type & decay filters ---
const typeFilter = document.getElementById('typeFilter');
Object.keys(DATA.stats.by_type).sort().forEach(t => {
  const o = document.createElement('option');
  o.value = t; o.textContent = `${t} (${DATA.stats.by_type[t]})`;
  typeFilter.appendChild(o);
});
const decayFilter = document.getElementById('decayFilter');
Object.keys(DATA.stats.by_decay).sort().forEach(d => {
  const o = document.createElement('option');
  o.value = d; o.textContent = `${d} (${DATA.stats.by_decay[d]})`;
  decayFilter.appendChild(o);
});

// --- Browse grid ---
const grid = document.getElementById('grid');
const searchBox = document.getElementById('searchBox');
const resultCount = document.getElementById('resultCount');

function renderCards() {
  const q = searchBox.value.toLowerCase().trim();
  const t = typeFilter.value;
  const d = decayFilter.value;
  const filtered = DATA.memories.filter(m => {
    if (t && m.type !== t) return false;
    if (d && m.decay !== d) return false;
    if (!q) return true;
    return (m.name + ' ' + m.description + ' ' + m.body_excerpt + ' ' + m.tags.join(' ')).toLowerCase().includes(q);
  });
  // Cap render for performance — keep first 500 to keep DOM light
  const cap = 500;
  const display = filtered.slice(0, cap);
  grid.innerHTML = display.map(m => `
    <div class="card" onclick="showMemory('${m.slug.replace(/'/g, "\\'")}')">
      <div class="card-name">${escape(m.name)}</div>
      <div class="card-desc">${escape(m.description)}</div>
      <div class="card-meta">
        <span class="badge type-${m.type}">${escape(m.type)}</span>
        <span class="badge decay-${m.decay}">${escape(m.decay)}</span>
        ${m.tags.slice(0, 3).map(t => `<span class="badge tag">${escape(t)}</span>`).join('')}
      </div>
    </div>
  `).join('');
  resultCount.textContent = filtered.length === display.length
    ? `${filtered.length} results`
    : `${filtered.length} results (showing first ${cap})`;
}
function escape(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
[searchBox, typeFilter, decayFilter].forEach(el => el.addEventListener('input', renderCards));
renderCards();

// --- Memory modal ---
function showMemory(slug) {
  const m = memoryBySlug[slug];
  if (!m) return;
  // Find neighbors
  const neighbors = [];
  for (const e of DATA.edges) {
    if (e.from === slug && memoryBySlug[e.to]) neighbors.push({ dir: 'out', type: e.type, slug: e.to, name: memoryBySlug[e.to].name });
    if (e.to === slug && memoryBySlug[e.from]) neighbors.push({ dir: 'in', type: e.type, slug: e.from, name: memoryBySlug[e.from].name });
  }
  const modal = document.getElementById('modal');
  modal.innerHTML = `
    <h2>${escape(m.name)}</h2>
    <div class="meta-row">
      <span class="badge type-${m.type}">${escape(m.type)}</span>
      <span class="badge decay-${m.decay}">${escape(m.decay)}</span>
      ${m.tags.map(t => `<span class="badge tag">${escape(t)}</span>`).join('')}
    </div>
    <div class="desc">${escape(m.description)}</div>
    <div class="body">${escape(m.body_excerpt)}${m.body_excerpt.length >= 400 ? '\\n\\n…' : ''}</div>
    <div class="path">${escape(m.rel_path)}${m.neo4j_id ? ' · neo4j_id=' + escape(m.neo4j_id) : ''}</div>
    ${neighbors.length ? `
      <div class="neighbors">
        <h3>Related (${neighbors.length})</h3>
        ${neighbors.map(n => `<div>${n.dir === 'out' ? '→' : '←'} <a onclick="showMemory('${n.slug.replace(/'/g, "\\'")}')">${escape(n.name)}</a> <span style="color:#6e7681; font-size:11px;">[${escape(n.type)}]</span></div>`).join('')}
      </div>
    ` : ''}
  `;
  document.getElementById('modalBg').classList.add('show');
}
function closeModalIfBg(e) {
  if (e.target.id === 'modalBg') document.getElementById('modalBg').classList.remove('show');
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') document.getElementById('modalBg').classList.remove('show');
});

// --- Stats panel ---
const statCards = document.getElementById('statCards');
statCards.innerHTML = `
  <div class="stat-card"><div class="label">Total memories</div><div class="value">${DATA.stats.total.toLocaleString()}</div></div>
  <div class="stat-card"><div class="label">Curated edges</div><div class="value">${(DATA.stats.helix_edge_count||0).toLocaleString()}</div></div>
  <div class="stat-card"><div class="label">Historical edges</div><div class="value">${(DATA.stats.backup_edge_count||0).toLocaleString()}</div></div>
  <div class="stat-card"><div class="label">Active skills</div><div class="value">${(DATA.stats.skill_count||0)}</div></div>
  <div class="stat-card"><div class="label">Memory types</div><div class="value">${Object.keys(DATA.stats.by_type).length}</div></div>
  <div class="stat-card"><div class="label">Distinct tags</div><div class="value">${DATA.stats.top_tags.length >= 30 ? '30+' : DATA.stats.top_tags.length}</div></div>
`;

function renderBars(containerId, entries, total) {
  const container = document.getElementById(containerId);
  const max = Math.max(...entries.map(e => e[1]));
  container.innerHTML = entries.map(([name, count]) => `
    <div class="bar-row">
      <div class="name">${escape(name)}</div>
      <div class="bar"><div style="width: ${(count / max * 100).toFixed(1)}%;"></div></div>
      <div class="count">${count}</div>
    </div>
  `).join('');
}
renderBars('typeChart', Object.entries(DATA.stats.by_type).sort((a,b) => b[1] - a[1]), DATA.stats.total);
renderBars('decayChart', Object.entries(DATA.stats.by_decay).sort((a,b) => b[1] - a[1]), DATA.stats.total);
renderBars('tagChart', DATA.stats.top_tags, DATA.stats.total);

// --- Network graph ---
let visNetwork = null;
let edgeMode = 'helix';   // 'helix' | 'all'
let showSkills = true;
let showSessions = true;

const TYPE_COLORS = {
  concept:   '#a78bfa',
  event:     '#60a5fa',
  project:   '#4ade80',
  reference: '#f59e0b',
  feedback:  '#f87171',
  memory:    '#6b7280',
  agent:     '#f472b6',
  entity:    '#38bdf8',
  platform:  '#fb923c',
};

function setEdgeMode(mode) {
  edgeMode = mode;
  document.getElementById('btnHelixEdges').classList.toggle('active', mode === 'helix');
  document.getElementById('btnAllEdges').classList.toggle('active', mode === 'all');
  buildGraph();
}
function toggleSkills() {
  showSkills = !showSkills;
  document.getElementById('btnShowSkills').classList.toggle('active', showSkills);
  buildGraph();
}
function toggleSessions() {
  showSessions = !showSessions;
  document.getElementById('btnShowSessions').classList.toggle('active', showSessions);
  buildGraph();
}

function buildGraph() {
  const edges = edgeMode === 'helix' ? DATA.helix_edges : DATA.edges;
  const nodeSet = {};  // slug -> vis node obj

  // Add skill nodes
  if (showSkills && DATA.skills) {
    for (const s of DATA.skills) {
      const isBrain = s.role === 'brain_region';
      const col = isBrain ? '#00d9a6' : '#f59e0b';
      nodeSet[s.slug] = {
        id: s.slug,
        label: s.name.length > 22 ? s.name.slice(0, 20) + '…' : s.name,
        title: s.name + ' [' + (isBrain ? 'brain region' : 'operating skill') + ']\n' + s.description,
        color: { background: col, border: col, highlight: { background: col, border: '#fff' } },
        shadow: { enabled: true, color: col, size: 22, x: 0, y: 0 },
        shape: isBrain ? 'diamond' : 'star',
        size: isBrain ? 18 : 16,
        font: { color: '#ffffff', size: 10, bold: true, strokeWidth: 2, strokeColor: '#0d0d0f' },
        group: 'skill',
      };
    }
  }

  // Add memory/agent nodes that appear in edges
  for (const e of edges) {
    for (const slug of [e.from, e.to]) {
      if (nodeSet[slug]) continue;
      const m = memoryBySlug[slug];
      if (!m) continue;
      if (!showSessions && (m.type === 'event' || m.type === 'session')) continue;
      const col = TYPE_COLORS[m.type] || '#6b7280';
      nodeSet[slug] = {
        id: slug,
        label: m.name.length > 26 ? m.name.slice(0, 24) + '…' : m.name,
        title: m.name + ' [' + m.type + ']',
        color: { background: col, border: col, highlight: { background: col, border: '#fff' } },
        shadow: { enabled: true, color: col + '88', size: 12, x: 0, y: 0 },
        shape: 'dot',
        size: 8,
        font: { color: 'rgba(220,221,222,0.85)', size: 10, strokeWidth: 2, strokeColor: '#0d0d0f' },
      };
    }
  }

  // Filter edges: only keep those where both endpoints are in nodeSet
  const visEdges = [];
  const seenEdge = new Set();
  edges.forEach((e, i) => {
    if (!nodeSet[e.from] || !nodeSet[e.to]) return;
    const key = e.from + '→' + e.to;
    if (seenEdge.has(key)) return;
    seenEdge.add(key);
    visEdges.push({
      id: i,
      from: e.from,
      to: e.to,
      label: e.type,
      arrows: 'to',
      color: { color: '#30363d', highlight: '#58a6ff' },
      font: { color: '#6e7681', size: 9, strokeWidth: 0 },
    });
  });

  const visNodes = Object.values(nodeSet);
  const container = document.getElementById('network');

  const OBS_OPTS = {
    nodes: {
      shape: 'dot',
      size: 7,
      borderWidth: 0,
      font: { color: 'rgba(220,221,222,0.85)', size: 10, face: 'system-ui', strokeWidth: 2, strokeColor: '#0d0d0f' },
      shadow: { enabled: true, size: 18, x: 0, y: 0 },
    },
    edges: {
      width: 0.8,
      color: { color: '#2a2a3a', highlight: '#7c3aed', hover: '#a78bfa' },
      smooth: { type: 'continuous', roundness: 0.4 },
      font: { size: 0 },
      arrows: { to: { enabled: true, scaleFactor: 0.4 } },
    },
    physics: {
      stabilization: { iterations: 400, fit: true },
      barnesHut: { gravitationalConstant: -5000, springLength: 160, springConstant: 0.04, centralGravity: 0.15, damping: 0.09 },
    },
    interaction: { hover: true, tooltipDelay: 80, zoomView: true, navigationButtons: false },
    background: { color: '#0d0d0f' },
  };

  if (visNetwork) {
    visNetwork.setData({ nodes: new vis.DataSet(visNodes), edges: new vis.DataSet(visEdges) });
  } else {
    visNetwork = new vis.Network(container, { nodes: new vis.DataSet(visNodes), edges: new vis.DataSet(visEdges) }, OBS_OPTS);
    visNetwork.on('click', params => {
      if (!params.nodes.length) return;
      const nid = params.nodes[0];
      if (nid.startsWith('skill_')) {
        const s = DATA.skills.find(x => x.slug === nid);
        if (s) {
          document.getElementById('modal').innerHTML = `
            <h2>${escape(s.name)}</h2>
            <div class="meta-row"><span class="badge type-concept">${escape(s.role.replace('_', ' '))}</span></div>
            <div class="desc">${escape(s.description)}</div>
            <div class="path">${escape(s.location)}</div>
          `;
          document.getElementById('modalBg').classList.add('show');
        }
      } else {
        showMemory(nid);
      }
    });
  }
}

function initGraph() {
  buildGraph();
}

// --- Dreams panel ---
function relTime(isoOrEpoch) {
  if (!isoOrEpoch) return 'unknown';
  const t = typeof isoOrEpoch === 'number' ? new Date(isoOrEpoch * 1000) : new Date(isoOrEpoch);
  if (isNaN(t)) return 'unknown';
  const sec = (Date.now() - t.getTime()) / 1000;
  if (sec < 60) return 'just now';
  if (sec < 3600) return Math.floor(sec / 60) + 'm ago';
  if (sec < 86400) return Math.floor(sec / 3600) + 'h ago';
  return Math.floor(sec / 86400) + 'd ago';
}

function renderHeartbeat() {
  const hb = DATA.heartbeat;
  const c = document.getElementById('dreamsHeartbeat');
  if (!hb) {
    c.innerHTML = '<div class="dream-empty">No heartbeat.json found yet — daemon hasn\'t run.</div>';
    return;
  }
  const status = hb.health_status || 'GREEN';
  c.innerHTML = `
    <div class="heartbeat">
      <span><span class="label">health</span><span class="health-${escape(status)}">${escape(status)}</span></span>
      <span><span class="label">last deep sleep</span><b>${escape(relTime(hb.last_deep_sleep))}</b></span>
      <span><span class="label">last REM</span><b>${escape(relTime(hb.last_rem))}</b></span>
      <span><span class="label">deep sleeps today</span><b>${hb.deep_sleep_count_today ?? 0}</b></span>
      <span><span class="label">REM today</span><b>${hb.rem_count_today ?? 0}</b></span>
      <span><span class="label">active session</span><b>${hb.active_chat_session ? 'yes' : 'no'}</b></span>
    </div>
  `;
}

function renderDreamControl() {
  const c = document.getElementById('dreamsControl');
  const cmd = `python "{{WORKSPACE}}\\\\skills\\\\dreaming\\\\dreaming_daemon.py" once --workspace "{{WORKSPACE}}"`;
  c.innerHTML = `
    <div class="control-card">
      <h3>Trigger a dream cycle</h3>
      <div class="cmd" id="cmdText">${escape(cmd)}</div>
      <button onclick="copyCmd()">📋 Copy command</button>
      <button class="secondary" onclick="alert('Or double-click \\'Dream Cycle.bat\\' on your Desktop.')">…or use the .bat</button>
      <span class="toast" id="copyToast">Copied!</span>
      <div style="color:#8b949e; font-size:12px; margin-top:10px;">
        Refresh this page after the cycle completes (or use <b>Synapse Viewer (refresh).bat</b>) to see the new wake-brief.
      </div>
    </div>
  `;
}

function copyCmd() {
  const txt = document.getElementById('cmdText').textContent;
  const toast = document.getElementById('copyToast');
  const showToast = () => {
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 1500);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(showToast).catch(() => fallbackCopy(txt, showToast));
  } else {
    fallbackCopy(txt, showToast);
  }
}
function fallbackCopy(txt, cb) {
  const ta = document.createElement('textarea');
  ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); cb(); }
  catch { alert('Copy failed — select the command above manually.'); }
  document.body.removeChild(ta);
}

function renderDreamsList() {
  const list = document.getElementById('dreamsList');
  if (!DATA.wake_briefs.length) {
    list.innerHTML = '<div class="dream-empty">No wake-briefs yet. Run a dream cycle to generate the first one.</div>';
    return;
  }
  list.innerHTML = DATA.wake_briefs.map((wb, i) => {
    const insightCount = (wb.surfaced_insights_from_dream || []).length;
    const threadCount = (wb.open_threads || []).length;
    const mood = (wb.mood && wb.mood.end_state) || 'unknown';
    const headline = wb.headline || '(no headline)';
    const date = (wb._filename || '').replace(/^wake-brief-/, '').replace(/\.json$/, '');
    return `
      <div class="dream-card" onclick="showDream(${i})">
        <div class="top">
          <span class="date">${escape(date)}</span>
          ${i === 0 ? '<span class="badge latest">latest</span>' : ''}
          <span class="headline">${escape(headline)}</span>
        </div>
        <div class="meta-row">
          <span><b>mood</b> ${escape(mood)}</span>
          <span><b>${threadCount}</b> open threads</span>
          <span><b>${insightCount}</b> surfaced insights</span>
          <span style="color:#6e7681;">${escape(relTime(wb._mtime))}</span>
        </div>
      </div>
    `;
  }).join('');
}

function showDream(idx) {
  const wb = DATA.wake_briefs[idx];
  if (!wb) return;
  const insights = wb.surfaced_insights_from_dream || [];
  const threads = wb.open_threads || [];
  const loads = wb.next_session_suggested_loads || {};
  const gs = wb.graph_state || {};
  const mood = wb.mood || {};
  const wakeVoice = wb.wake_voice || {};

  const html = `
    <h2>${escape(wb._filename || 'wake-brief')}</h2>
    <div class="desc"><b>Headline:</b> ${escape(wb.headline || '(none)')}</div>
    <div style="margin-bottom: 16px;">
      <div class="meta-row" style="margin-bottom:6px;">
        <span class="badge type-event">mood: ${escape(mood.end_state || 'unknown')}</span>
        ${mood.energy ? `<span class="badge tag">energy: ${escape(mood.energy)}</span>` : ''}
        ${mood.valence ? `<span class="badge tag">valence: ${escape(mood.valence)}</span>` : ''}
      </div>
      ${wakeVoice.first_line_template ? `<div style="background:#0d1117; padding:8px 12px; border-left:3px solid #d2a8ff; border-radius:0 4px 4px 0; font-style:italic; color:#c9d1d9;">${escape(wakeVoice.first_line_template)}</div>` : ''}
    </div>
    ${threads.length ? `
      <h3 style="margin:16px 0 8px; color:#c9d1d9; font-size:14px;">Open threads (${threads.length})</h3>
      <div class="body" style="max-height:200px;">${threads.map(t => '• ' + escape(typeof t === 'string' ? t : (t.summary || JSON.stringify(t)))).join('\\n')}</div>
    ` : ''}
    ${insights.length ? `
      <h3 style="margin:16px 0 8px; color:#c9d1d9; font-size:14px;">Surfaced insights (${insights.length})</h3>
      <div class="body" style="max-height:240px;">${insights.map(s =>
        `[${escape(s.type || '?')}, ${escape(s.priority || '?')}] ${escape(s.summary || '')}`
      ).join('\\n\\n')}</div>
    ` : ''}
    ${(loads.always || []).length || (loads.today_specific || []).length ? `
      <h3 style="margin:16px 0 8px; color:#c9d1d9; font-size:14px;">Next-session suggested loads</h3>
      <div style="margin-bottom:6px;"><b style="color:#8b949e;">Always:</b> ${(loads.always || []).map(l => `<span class="badge tag">${escape(l)}</span>`).join(' ')}</div>
      ${(loads.today_specific || []).length ? `<div><b style="color:#8b949e;">Today-specific:</b> ${(loads.today_specific || []).map(l => `<span class="badge tag">${escape(l)}</span>`).join(' ')}</div>` : ''}
    ` : ''}
    ${Object.keys(gs).length ? `
      <h3 style="margin:16px 0 8px; color:#c9d1d9; font-size:14px;">Graph state</h3>
      <div class="body">${Object.entries(gs).map(([k, v]) => `${escape(k)}: ${escape(typeof v === 'object' ? JSON.stringify(v) : String(v))}`).join('\\n')}</div>
    ` : ''}
    <div class="path">${escape('dreams/' + (wb._filename || ''))}</div>
  `;
  document.getElementById('modal').innerHTML = html;
  document.getElementById('modalBg').classList.add('show');
}

renderHeartbeat();
renderDreamControl();
renderDreamsList();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
