"""
synapse_server.py — Live backend for the Synapse viewer.

Serves the viewer at / and fresh Helix data at /api/data.
Port: 8899  (same slot memory-graph-viewer used to occupy)

Run:
    python synapse_server.py
    or: python -m uvicorn synapse_server:app --host 127.0.0.1 --port 8899 --reload
"""
from __future__ import annotations
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Need PyYAML: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

import subprocess
import urllib.request
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

ROOT    = Path(r"{{WORKSPACE}}")
BACKUP  = Path(os.environ.get("WORKSPACE_ROOT", str(ROOT))) / "helix-backups" / "neo4j-export.json"
PORT    = 8899

_FM_RE = re.compile(r"^---\n(.*?)\n---\s*?\n(.*)", re.DOTALL)

_NEO4J_TYPE_MAP = {
    "identity":  "concept",
    "session":   "event",
    "project":   "project",
    "reference": "reference",
    "feedback":  "feedback",
    "concept":   "concept",
}


# ---------------------------------------------------------------------------
# Data loading (same logic as build_synapse_viewer.py)
# ---------------------------------------------------------------------------

def _parse_md(path: Path, root: Path) -> dict | None:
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
    raw_date = fm.get("date") or fm.get("created") or ""
    return {
        "slug":         path.stem,
        "name":         str(fm.get("name", path.stem)),
        "description":  str(fm.get("description", "")),
        "type":         str(fm.get("type", path.parent.name.rstrip("s"))),
        "decay":        str(fm.get("decay", "medium")),
        "tags":         [str(t) for t in (fm.get("tags") or []) if isinstance(t, str)][:10],
        "body_excerpt": body[:400],
        "rel_path":     str(path.relative_to(root)).replace("\\", "/"),
        "neo4j_id":     fm.get("neo4j_id"),
        "date":         str(raw_date)[:10] if raw_date else "",
    }


def _load_skills(root: Path) -> list:
    skills = []
    brain_dir = root / "skills"
    if brain_dir.exists():
        for skill_dir in sorted(brain_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            desc = ""
            skill_md = skill_dir / "SKILL.md"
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
                "slug":        "skill_" + skill_dir.name.replace("-", "_"),
                "name":        skill_dir.name,
                "role":        "brain_region",
                "location":    str(skill_dir),
                "description": desc or f"Brain region: {skill_dir.name}",
            })

    ops_active = ["web-stack-coding", "code-masterclass"]
    ops_dir = Path(os.environ.get("WORKSPACE_ROOT", str(ROOT))) / "skills"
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
                    "slug":        "skill_" + name.replace("-", "_"),
                    "name":        name,
                    "role":        "operating_skill",
                    "location":    str(skill_dir),
                    "description": desc or f"Operating skill: {name}",
                })
    return skills


def _load_backup_nodes(backup_path: Path, existing_slugs: set) -> tuple[list, list]:
    if not backup_path.exists():
        return [], []
    raw = json.loads(backup_path.read_text(encoding="utf-8"))
    id_to_slug: dict[int, str] = {}
    new_memories: list[dict] = []
    seen_slugs = set(existing_slugs)

    for n in raw.get("nodes", []):
        nid  = n.get("_id")
        slug = n.get("id")
        if not slug:
            name_val = n.get("name") or ""
            slug = re.sub(r"[^a-z0-9]+", "_", name_val.lower()).strip("_") or f"neo4j_{nid}"
        id_to_slug[nid] = slug
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)

        labels   = n.get("_labels") or ["Memory"]
        label    = labels[0] if labels else "Memory"
        neo_type = n.get("type", "")
        mem_type = _NEO4J_TYPE_MAP.get(neo_type, label.lower())
        content  = str(n.get("content") or n.get("description") or "")
        name     = str(n.get("name") or content[:60] or slug)
        tags     = [str(t) for t in (n.get("tags") or []) if isinstance(t, (str, int))][:10]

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

    new_edges = []
    for r in raw.get("relationships", []):
        src = id_to_slug.get(r.get("_src"))
        tgt = id_to_slug.get(r.get("_dst"))
        if src and tgt:
            new_edges.append({"from": src, "to": tgt, "type": r.get("_type", "RELATES_TO")})

    return new_memories, new_edges


def load_data() -> dict:
    md_files = list((ROOT / "memory").rglob("*.md"))
    memories = [m for p in md_files if (m := _parse_md(p, ROOT))]

    existing_slugs = {m["slug"] for m in memories}
    backup_mems, backup_edges = _load_backup_nodes(BACKUP, existing_slugs)
    memories.extend(backup_mems)

    rel_path = ROOT / "memory" / "relationships.json"
    helix_edges: list[dict] = []
    if rel_path.exists():
        try:
            helix_edges = json.loads(rel_path.read_text(encoding="utf-8")).get("edges", [])
        except json.JSONDecodeError:
            pass

    skills = _load_skills(ROOT)

    dreams_dir = ROOT / "dreams"
    wake_briefs = []
    if dreams_dir.exists():
        for jf in sorted(dreams_dir.glob("wake-brief-*.json"), reverse=True):
            try:
                wb = json.loads(jf.read_text(encoding="utf-8"))
                wb["_filename"] = jf.name
                wb["_mtime"]    = jf.stat().st_mtime
                wake_briefs.append(wb)
            except (json.JSONDecodeError, OSError):
                continue

    heartbeat = None
    for hb in (ROOT / "heartbeat.json", ROOT / "memory" / "heartbeat.json"):
        if hb.exists():
            try:
                heartbeat = json.loads(hb.read_text(encoding="utf-8"))
                break
            except json.JSONDecodeError:
                pass

    type_counts  = Counter(m["type"]  for m in memories)
    decay_counts = Counter(m["decay"] for m in memories)
    tag_counts   = Counter(t for m in memories for t in m["tags"])
    all_edges    = helix_edges + backup_edges

    return {
        "memories":     memories,
        "edges":        all_edges,
        "helix_edges":  helix_edges,
        "backup_edges": backup_edges,
        "skills":       skills,
        "wake_briefs":  wake_briefs,
        "heartbeat":    heartbeat,
        "stats": {
            "total":             len(memories),
            "by_type":           dict(type_counts),
            "by_decay":          dict(decay_counts),
            "top_tags":          tag_counts.most_common(30),
            "edge_count":        len(all_edges),
            "helix_edge_count":  len(helix_edges),
            "backup_edge_count": len(backup_edges),
            "skill_count":       len(skills),
            "wake_brief_count":  len(wake_briefs),
            "root":              str(ROOT),
        },
    }


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="Synapse Viewer", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


DREAM_DAEMON = ROOT / "skills" / "dreaming" / "dreaming_daemon.py"

DREAM_MODES = {
    "deep": {
        "label": "Deep Sleep",
        "trigger": "Long idle / overflow",
        "outputs": "Consolidation, garbage collection, topology pass, completed-task reflection",
        "cmd": ["python", str(DREAM_DAEMON), "once", "--workspace", str(ROOT), "--force", "--cycle", "deep"],
        "available": True,
    },
    "rem": {
        "label": "REM",
        "trigger": "Short idle (15 min – 4 h)",
        "outputs": "Generative play, hypotheses, low-priority ASES proposals",
        "cmd": ["python", str(DREAM_DAEMON), "once", "--workspace", str(ROOT), "--force", "--cycle", "rem"],
        "available": True,
    },
    "synthesis": {
        "label": "Synthesis",
        "trigger": "Weekly / on-demand",
        "outputs": "Cross-session insights, theme extraction, contradictions surfaced",
        "cmd": None,
        "available": False,
        "note": "Daemon not yet implemented — v3 design doc only",
    },
    "longitudinal": {
        "label": "Longitudinal",
        "trigger": "Monthly / on-demand",
        "outputs": "Trajectory analysis, calibration deltas, identity-drift detection",
        "cmd": None,
        "available": False,
        "note": "Daemon not yet implemented — v3 design doc only",
    },
    "predictive": {
        "label": "Predictive",
        "trigger": "Pre-wake (last 30 min before session)",
        "outputs": "Wake-brief with anticipated topics, files, suggested actions",
        "cmd": None,
        "available": False,
        "note": "Daemon not yet implemented — v3 design doc only",
    },
}


@app.get("/health")
def health():
    return {"status": "ok", "service": "synapse-server", "port": PORT}


@app.get("/api/dream/modes")
def dream_modes():
    return {k: {kk: vv for kk, vv in v.items() if kk != "cmd"} for k, v in DREAM_MODES.items()}


@app.post("/api/dream/run")
def dream_run(mode: str = "deep"):
    if mode not in DREAM_MODES:
        raise HTTPException(status_code=400, detail=f"Unknown mode '{mode}'. Choose: {list(DREAM_MODES)}")
    m = DREAM_MODES[mode]
    if not m["available"]:
        raise HTTPException(status_code=400, detail=m.get("note", "Mode not available"))
    if not DREAM_DAEMON.exists():
        raise HTTPException(status_code=500, detail=f"Daemon not found: {DREAM_DAEMON}")
    try:
        result = subprocess.run(
            m["cmd"],
            capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        )
        return {
            "mode":     mode,
            "label":    m["label"],
            "exit_code": result.returncode,
            "stdout":   result.stdout[-3000:] if result.stdout else "",
            "stderr":   result.stderr[-1000:] if result.stderr else "",
            "success":  result.returncode == 0,
        }
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Dream cycle timed out after 120s")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/data")
def api_data():
    return JSONResponse(content=load_data())


@app.get("/api/diagnostics")
def diagnostics():
    results = {}

    # Ollama
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            tags = json.loads(r.read())
        models = [m["name"] for m in tags.get("models", [])]
        results["ollama"] = {"ok": True, "models": models[:5]}
    except Exception as e:
        results["ollama"] = {"ok": False, "error": str(e)}

    # Qdrant
    try:
        with urllib.request.urlopen("http://localhost:6333/collections", timeout=3) as r:
            qdata = json.loads(r.read())
        collections = [c["name"] for c in qdata.get("result", {}).get("collections", [])]
        results["qdrant"] = {"ok": True, "collections": collections}
    except Exception as e:
        results["qdrant"] = {"ok": False, "error": str(e)}

    # Helix API
    try:
        with urllib.request.urlopen("http://localhost:3737/health", timeout=3) as r:
            hdata = json.loads(r.read())
        results["helix_api"] = {"ok": True, "version": hdata.get("version", "?")}
    except Exception as e:
        results["helix_api"] = {"ok": False, "error": str(e)}

    # Heartbeat
    hb_path = ROOT / "heartbeat.json"
    if hb_path.exists():
        try:
            hb = json.loads(hb_path.read_text(encoding="utf-8"))
            results["heartbeat"] = {"ok": True, "health_status": hb.get("health_status", "?"),
                                    "active_session": hb.get("active_chat_session", False),
                                    "last_rem": hb.get("last_rem"), "last_deep_sleep": hb.get("last_deep_sleep")}
        except Exception as e:
            results["heartbeat"] = {"ok": False, "error": str(e)}
    else:
        results["heartbeat"] = {"ok": False, "error": "heartbeat.json not found"}

    # Dreaming daemon
    daemon_path = ROOT / "skills" / "dreaming" / "dreaming_daemon.py"
    results["dreaming_daemon"] = {"ok": daemon_path.exists(), "path": str(daemon_path)}

    return results


@app.get("/api/heartbeat")
def get_heartbeat():
    hb_path = ROOT / "heartbeat.json"
    if not hb_path.exists():
        return {}
    try:
        return json.loads(hb_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _write_heartbeat(updates: dict):
    hb_path = ROOT / "heartbeat.json"
    hb = {}
    if hb_path.exists():
        try:
            hb = json.loads(hb_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    hb.update(updates)
    hb_path.write_text(json.dumps(hb, indent=2), encoding="utf-8")
    return hb


@app.post("/api/heartbeat/goodnight")
def heartbeat_goodnight():
    from datetime import datetime, timezone, timedelta
    long_ago = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    hb = _write_heartbeat({
        "active_chat_session": False,
        "last_user_input": long_ago,
        "last_skill_call": long_ago,
        "health_status": "GREEN",
    })
    return {"ok": True, "message": "Goodnight mode set — deep sleep eligible", "heartbeat": hb}


@app.post("/api/heartbeat/idle-rem")
def heartbeat_idle_rem():
    from datetime import datetime, timezone, timedelta
    twenty_min_ago = (datetime.now(timezone.utc) - timedelta(minutes=25)).isoformat()
    hb = _write_heartbeat({
        "active_chat_session": False,
        "last_user_input": twenty_min_ago,
        "last_skill_call": twenty_min_ago,
        "health_status": "GREEN",
    })
    return {"ok": True, "message": "Idle REM mode set", "heartbeat": hb}


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(content=VIEWER_HTML)


# ---------------------------------------------------------------------------
# Viewer HTML — fetches /api/data on load; refresh button in header
# ---------------------------------------------------------------------------

VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Synapse Viewer</title>
<script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
<style>
  :root {
    --bg:#111111; --bg2:#191919; --bg3:#242424; --border:#2e2e2e;
    --text:#dcddde; --muted:#6e7070; --accent:#7c3aed; --accent2:#a78bfa;
    --cyan:#00d9a6; --orange:#f59e0b; --blue:#60a5fa; --green:#4ade80;
    --purple:#c084fc; --red:#f87171; --yellow:#fbbf24;
  }
  * { box-sizing: border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif; background:var(--bg); color:var(--text); font-size:14px; }

  header { background:var(--bg2); padding:10px 20px; border-bottom:1px solid var(--border); display:flex; align-items:center; gap:20px; flex-wrap:wrap; }
  header h1 { margin:0; font-size:16px; font-weight:600; color:var(--accent2); letter-spacing:.02em; }
  header .stats { display:flex; gap:18px; font-size:12px; color:var(--muted); flex:1; flex-wrap:wrap; }
  header .stats b { color:var(--accent2); font-weight:600; }
  .refresh-btn { background:var(--bg3); border:1px solid var(--border); color:var(--muted); padding:5px 12px; border-radius:6px; font-size:12px; cursor:pointer; display:flex; align-items:center; gap:6px; transition:all .15s; }
  .refresh-btn:hover { border-color:var(--accent2); color:var(--text); }
  .refresh-btn.spinning svg { animation:spin .7s linear infinite; }
  @keyframes spin { to { transform:rotate(360deg); } }
  .last-updated { font-size:11px; color:var(--muted); white-space:nowrap; }

  nav { background:var(--bg2); border-bottom:1px solid var(--border); padding:0 20px; display:flex; gap:2px; }
  nav button { background:none; border:none; color:var(--muted); padding:10px 16px; cursor:pointer; font-size:13px; border-bottom:2px solid transparent; transition:color .15s; }
  nav button:hover { color:var(--text); }
  nav button.active { color:var(--accent2); border-bottom-color:var(--accent); }

  main { padding:20px; }
  .panel { display:none; }
  .panel.active { display:block; }

  /* Loading overlay */
  #loadingOverlay { position:fixed; inset:0; background:var(--bg); display:flex; flex-direction:column; align-items:center; justify-content:center; z-index:200; gap:14px; }
  #loadingOverlay .spinner { width:36px; height:36px; border:3px solid var(--border); border-top-color:var(--accent2); border-radius:50%; animation:spin .8s linear infinite; }
  #loadingOverlay p { color:var(--muted); font-size:13px; margin:0; }
  #loadingOverlay.hidden { display:none; }

  /* Error banner */
  #errorBanner { display:none; background:#f8717122; border:1px solid var(--red); color:var(--red); padding:10px 16px; border-radius:6px; margin:16px 20px; font-size:13px; }
  #errorBanner.show { display:block; }

  .toolbar { display:flex; gap:10px; margin-bottom:14px; flex-wrap:wrap; align-items:center; }
  .toolbar input[type=search] { background:var(--bg3); border:1px solid var(--border); color:var(--text); padding:7px 12px; border-radius:6px; min-width:260px; font-size:13px; outline:none; }
  .toolbar input[type=search]:focus { border-color:var(--accent); }
  .toolbar select { background:var(--bg3); border:1px solid var(--border); color:var(--text); padding:7px 12px; border-radius:6px; font-size:13px; }
  .toolbar .count { color:var(--muted); margin-left:auto; font-size:12px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:10px; }
  .card { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:12px 14px; cursor:pointer; transition:border-color .15s,background .15s; overflow:hidden; }
  .card:hover { border-color:var(--accent); background:var(--bg3); }
  .card-name { font-weight:600; color:var(--text); margin-bottom:5px; line-height:1.3; word-break:break-word; font-size:13px; }
  .card-desc { color:var(--muted); font-size:12px; margin-bottom:9px; line-height:1.4; max-height:54px; overflow:hidden; }
  .card-meta { display:flex; gap:5px; flex-wrap:wrap; font-size:11px; }
  .badge { padding:1px 7px; border-radius:10px; font-weight:500; }
  .badge.type-concept   { background:#7c3aed22; color:var(--accent2); border:1px solid #7c3aed44; }
  .badge.type-event     { background:#60a5fa22; color:var(--blue);    border:1px solid #60a5fa44; }
  .badge.type-project   { background:#4ade8022; color:var(--green);   border:1px solid #4ade8044; }
  .badge.type-reference { background:#f59e0b22; color:var(--orange);  border:1px solid #f59e0b44; }
  .badge.type-feedback  { background:#f8717122; color:var(--red);     border:1px solid #f8717144; }
  .badge.type-memory    { background:#6e707022; color:var(--muted);   border:1px solid #6e707044; }
  .badge.type-unknown   { background:#6e707022; color:var(--muted);   border:1px solid #6e707044; }
  .badge.decay-slow,.badge.decay-medium,.badge.decay-fast { background:var(--bg3); color:var(--muted); border:1px solid var(--border); }
  .badge.tag { background:var(--bg3); color:var(--muted); }

  .stat-row { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; margin-bottom:20px; }
  .stat-card { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:14px 16px; }
  .stat-card .label { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.6px; }
  .stat-card .value { font-size:26px; font-weight:700; margin-top:4px; color:var(--accent2); }
  .bar-row { display:flex; align-items:center; gap:10px; margin-bottom:4px; font-size:12px; }
  .bar-row .name { width:130px; color:var(--text); }
  .bar-row .bar { flex:1; height:14px; background:var(--bg3); border-radius:3px; overflow:hidden; }
  .bar-row .bar > div { height:100%; background:linear-gradient(90deg,var(--accent),var(--accent2)); }
  .bar-row .count { width:46px; text-align:right; color:var(--muted); }

  #network { height:calc(100vh - 280px); background:#0d0d0f; border:1px solid var(--border); border-radius:8px; overflow:hidden; }
  .graph-toolbar { display:flex; gap:7px; margin-bottom:8px; flex-wrap:wrap; align-items:center; }
  .graph-btn { background:var(--bg3); border:1px solid var(--border); color:var(--muted); padding:4px 11px; border-radius:20px; font-size:11px; cursor:pointer; transition:all .15s; }
  .graph-btn:hover { border-color:var(--accent2); color:var(--text); }
  .graph-btn.active { background:var(--accent); border-color:var(--accent); color:#fff; }
  .graph-legend { display:flex; gap:12px; margin-left:auto; flex-wrap:wrap; }
  .graph-legend-item { display:flex; align-items:center; gap:4px; font-size:11px; color:var(--muted); }
  .graph-legend-dot { width:8px; height:8px; border-radius:50%; }
  /* Timeline filter bar */
  .timeline-bar { display:flex; gap:10px; align-items:center; margin-bottom:8px; flex-wrap:wrap; padding:8px 12px; background:var(--bg2); border:1px solid var(--border); border-radius:6px; font-size:12px; }
  .timeline-bar label { color:var(--muted); white-space:nowrap; }
  .timeline-bar input[type=date] { background:var(--bg3); border:1px solid var(--border); color:var(--text); padding:4px 8px; border-radius:5px; font-size:12px; }
  .timeline-bar input[type=date]:focus { outline:none; border-color:var(--accent); }
  .timeline-bar .tl-count { color:var(--accent2); font-weight:600; margin-left:4px; }
  .timeline-bar .tl-reset { background:none; border:1px solid var(--border); color:var(--muted); padding:3px 9px; border-radius:12px; font-size:11px; cursor:pointer; }
  .timeline-bar .tl-reset:hover { border-color:var(--accent2); color:var(--text); }

  .heartbeat { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:12px 16px; margin-bottom:14px; display:flex; gap:20px; flex-wrap:wrap; align-items:center; }
  .heartbeat .label { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.5px; margin-right:4px; }
  .heartbeat .health-GREEN { color:var(--green); font-weight:600; }
  .heartbeat .health-AMBER { color:var(--yellow); font-weight:600; }
  .heartbeat .health-RED   { color:var(--red);   font-weight:600; }
  /* Dream mode cards */
  .dream-modes { display:grid; grid-template-columns:repeat(auto-fill,minmax(280px,1fr)); gap:10px; margin-bottom:20px; }
  .dream-mode-card { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:14px 16px; }
  .dream-mode-card.available { border-color:#7c3aed44; }
  .dream-mode-card .mode-header { display:flex; align-items:center; justify-content:space-between; margin-bottom:8px; }
  .dream-mode-card .mode-name { font-weight:600; font-size:13px; color:var(--text); }
  .dream-mode-card .mode-trigger { font-size:11px; color:var(--muted); margin-bottom:6px; }
  .dream-mode-card .mode-outputs { font-size:11px; color:var(--muted); line-height:1.4; margin-bottom:10px; }
  .dream-mode-card .run-btn { background:var(--accent); border:none; color:white; padding:5px 14px; border-radius:5px; font-size:12px; cursor:pointer; transition:background .15s; }
  .dream-mode-card .run-btn:hover { background:var(--accent2); }
  .dream-mode-card .run-btn:disabled { background:var(--bg3); color:var(--muted); cursor:not-allowed; border:1px solid var(--border); }
  .dream-mode-card .mode-note { font-size:11px; color:var(--muted); font-style:italic; }
  .dream-status { background:var(--bg3); border:1px solid var(--border); border-radius:6px; padding:10px 14px; margin-bottom:14px; font-size:12px; display:none; }
  .dream-status.show { display:block; }
  .dream-status.running { border-color:var(--accent2); color:var(--accent2); }
  .dream-status.success { border-color:var(--green); color:var(--green); }
  .dream-status.error { border-color:var(--red); color:var(--red); }
  .dream-status pre { background:var(--bg2); padding:8px; border-radius:4px; font-size:11px; white-space:pre-wrap; word-break:break-word; max-height:200px; overflow-y:auto; color:var(--text); margin:6px 0 0; }
  .dream-card { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:12px 16px; margin-bottom:8px; cursor:pointer; transition:border-color .15s; }
  .dream-card:hover { border-color:var(--accent2); }
  .dream-card .top { display:flex; gap:10px; align-items:baseline; margin-bottom:5px; }
  .dream-card .date { color:var(--accent2); font-weight:600; font-size:13px; }
  .dream-card .badge.latest { background:#7c3aed33; color:var(--accent2); font-size:10px; }
  .dream-card .headline { color:var(--text); flex:1; font-size:12px; }
  .dream-card .meta-row { display:flex; gap:10px; font-size:11px; color:var(--muted); flex-wrap:wrap; }
  .dream-card .meta-row b { color:var(--text); }
  .dream-empty { color:var(--muted); padding:24px; text-align:center; background:var(--bg2); border:1px dashed var(--border); border-radius:8px; }

  .modal-bg { position:fixed; inset:0; background:rgba(0,0,0,.75); display:none; align-items:center; justify-content:center; z-index:100; padding:20px; }
  .modal-bg.show { display:flex; }
  .modal { background:var(--bg2); border:1px solid var(--border); border-radius:10px; max-width:800px; width:100%; max-height:90vh; overflow-y:auto; padding:22px; }
  .modal h2 { margin:0 0 10px; font-size:17px; word-break:break-word; color:var(--text); }
  .modal .meta-row { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px; }
  .modal .desc { color:var(--muted); margin-bottom:14px; line-height:1.5; word-break:break-word; }
  .modal .body { background:var(--bg); padding:12px; border-radius:6px; font-family:'Cascadia Code','Consolas',monospace; font-size:12px; line-height:1.5; white-space:pre-wrap; word-break:break-word; max-height:400px; overflow-y:auto; border:1px solid var(--border); color:var(--text); }
  .modal .path { font-size:11px; color:var(--muted); margin-top:10px; font-family:monospace; }
  .modal .neighbors { margin-top:12px; }
  .modal .neighbors h3 { font-size:12px; color:var(--muted); margin:0 0 6px; text-transform:uppercase; letter-spacing:.5px; }
  .modal .neighbors a { color:var(--accent2); text-decoration:none; cursor:pointer; }
  .modal .neighbors a:hover { text-decoration:underline; }

  /* Diagnostics grid */
  .diag-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(200px,1fr)); gap:8px; margin-bottom:16px; }
  .diag-card { background:var(--bg2); border:1px solid var(--border); border-radius:7px; padding:10px 14px; }
  .diag-card.ok { border-color:#4ade8044; }
  .diag-card.fail { border-color:#f8717144; }
  .diag-card .svc-name { font-size:12px; font-weight:600; color:var(--text); margin-bottom:4px; display:flex; align-items:center; gap:6px; }
  .diag-card .svc-dot { width:7px; height:7px; border-radius:50%; }
  .diag-card.ok .svc-dot { background:var(--green); }
  .diag-card.fail .svc-dot { background:var(--red); }
  .diag-card .svc-detail { font-size:11px; color:var(--muted); word-break:break-all; }
  /* Sleep controls */
  .sleep-controls { display:flex; gap:10px; margin-bottom:20px; flex-wrap:wrap; }
  .sleep-btn { padding:8px 18px; border-radius:6px; font-size:13px; cursor:pointer; border:none; font-weight:500; transition:all .15s; }
  .sleep-btn.rem { background:#7c3aed33; color:var(--accent2); border:1px solid #7c3aed55; }
  .sleep-btn.rem:hover { background:var(--accent); color:#fff; }
  .sleep-btn.goodnight { background:#60a5fa22; color:var(--blue); border:1px solid #60a5fa44; }
  .sleep-btn.goodnight:hover { background:var(--blue); color:#fff; }
  .sleep-btn:disabled { opacity:.5; cursor:not-allowed; }
  footer { text-align:center; color:var(--muted); padding:14px; font-size:11px; }
</style>
</head>
<body>

<div id="loadingOverlay">
  <div class="spinner"></div>
  <p>Loading Synapse data…</p>
</div>

<div id="errorBanner"></div>

<header>
  <h1>&#x2B21; Synapse</h1>
  <div class="stats">
    <span><b id="totalCount">—</b> memories</span>
    <span><b id="edgeCount">—</b> edges</span>
    <span><b id="skillCountHdr">—</b> skills</span>
  </div>
  <span class="last-updated" id="lastUpdated"></span>
  <button class="refresh-btn" id="refreshBtn" onclick="loadData()">
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
    Refresh
  </button>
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
    <h3 style="color:var(--muted);margin:20px 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.5px">By type</h3>
    <div id="typeChart"></div>
    <h3 style="color:var(--muted);margin:20px 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.5px">By decay class</h3>
    <div id="decayChart"></div>
    <h3 style="color:var(--muted);margin:20px 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.5px">Top 30 tags</h3>
    <div id="tagChart"></div>
  </div>

  <div class="panel" id="panel-graph">
    <div class="graph-toolbar">
      <button class="graph-btn active" id="btnHelixEdges" onclick="setEdgeMode('helix')">Curated edges</button>
      <button class="graph-btn" id="btnAllEdges" onclick="setEdgeMode('all')">All edges</button>
      <button class="graph-btn active" id="btnShowSkills" onclick="toggleSkills()">Skills</button>
      <button class="graph-btn active" id="btnShowSessions" onclick="toggleSessions()">Sessions</button>
      <div class="graph-legend">
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#4ade80"></div>Project</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#a78bfa"></div>Concept</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#60a5fa"></div>Event</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#00d9a6"></div>Brain region</div>
        <div class="graph-legend-item"><div class="graph-legend-dot" style="background:#f59e0b"></div>Operating skill</div>
      </div>
    </div>
    <div class="timeline-bar">
      <label>From</label>
      <input type="date" id="tlFrom" onchange="onDateFilter()">
      <label>to</label>
      <input type="date" id="tlTo" onchange="onDateFilter()">
      <span>— <span class="tl-count" id="tlCount">all</span> dated memories in range</span>
      <button class="tl-reset" onclick="resetDateFilter()">Clear</button>
    </div>
    <div id="network"></div>
  </div>

  <div class="panel" id="panel-dreams">
    <div id="dreamsHeartbeat"></div>
    <h3 style="color:var(--muted);margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.5px">System diagnostics</h3>
    <div class="diag-grid" id="diagGrid"></div>
    <div class="sleep-controls">
      <button class="sleep-btn rem" id="btnIdleRem" onclick="setSleepMode('rem')">Set Idle — REM</button>
      <button class="sleep-btn goodnight" id="btnGoodnight" onclick="setSleepMode('goodnight')">Goodnight (Deep Sleep)</button>
    </div>
    <h3 style="color:var(--muted);margin:0 0 10px;font-size:12px;text-transform:uppercase;letter-spacing:.5px">Dream modes</h3>
    <div class="dream-status" id="dreamStatus"></div>
    <div class="dream-modes" id="dreamModes"></div>
    <h3 style="color:var(--muted);margin:20px 0 10px;font-size:12px;text-transform:uppercase;letter-spacing:.5px">Wake-briefs</h3>
    <div id="dreamsList"></div>
  </div>
</main>

<div class="modal-bg" id="modalBg" onclick="closeModalIfBg(event)">
  <div class="modal" id="modal"></div>
</div>

<footer id="footerLine">Synapse · live data · <a href="/api/data" style="color:var(--muted)">raw JSON</a></footer>

<script>
let DATA = null;
let memoryBySlug = {};
let visNetwork = null;
let edgeMode = 'helix';
let showSkills = true;
let showSessions = true;

// ---- Data loading ----
async function loadData() {
  const btn = document.getElementById('refreshBtn');
  btn.classList.add('spinning');
  document.getElementById('errorBanner').classList.remove('show');

  try {
    const resp = await fetch('/api/data');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    DATA = await resp.json();
    memoryBySlug = Object.fromEntries(DATA.memories.map(m => [m.slug, m]));
    initApp();
    document.getElementById('loadingOverlay').classList.add('hidden');
    document.getElementById('lastUpdated').textContent = 'Updated ' + new Date().toLocaleTimeString();
  } catch (err) {
    const eb = document.getElementById('errorBanner');
    eb.textContent = 'Failed to load data: ' + err.message + '. Is synapse_server.py running?';
    eb.classList.add('show');
    document.getElementById('loadingOverlay').classList.add('hidden');
  } finally {
    btn.classList.remove('spinning');
  }
}

function initApp() {
  initHeader();
  initFilters();
  initDateFilter();
  renderCards();
  renderStats();
  renderHeartbeat();
  loadDiagnostics();
  renderDreamModes();
  renderDreamsList();
  if (document.getElementById('panel-graph').classList.contains('active')) buildGraph();
}

// ---- Header ----
function initHeader() {
  document.getElementById('totalCount').textContent = DATA.stats.total.toLocaleString();
  document.getElementById('edgeCount').textContent = (DATA.stats.helix_edge_count || DATA.stats.edge_count || 0).toLocaleString();
  document.getElementById('skillCountHdr').textContent = DATA.stats.skill_count || 0;
}

// ---- Tabs ----
document.querySelectorAll('nav button').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('panel-' + btn.dataset.panel).classList.add('active');
    if (btn.dataset.panel === 'graph' && DATA) initGraph();
  };
});

// ---- Filters ----
function initFilters() {
  const tf = document.getElementById('typeFilter');
  tf.innerHTML = '<option value="">All types</option>';
  Object.keys(DATA.stats.by_type).sort().forEach(t => {
    const o = document.createElement('option');
    o.value = t; o.textContent = `${t} (${DATA.stats.by_type[t]})`;
    tf.appendChild(o);
  });
  const df = document.getElementById('decayFilter');
  df.innerHTML = '<option value="">All decay</option>';
  Object.keys(DATA.stats.by_decay).sort().forEach(d => {
    const o = document.createElement('option');
    o.value = d; o.textContent = `${d} (${DATA.stats.by_decay[d]})`;
    df.appendChild(o);
  });
}

// ---- Browse grid ----
const searchBox   = document.getElementById('searchBox');
const typeFilter  = document.getElementById('typeFilter');
const decayFilter = document.getElementById('decayFilter');
const grid        = document.getElementById('grid');
const resultCount = document.getElementById('resultCount');

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function renderCards() {
  if (!DATA) return;
  const q = searchBox.value.toLowerCase().trim();
  const t = typeFilter.value;
  const d = decayFilter.value;
  const filtered = DATA.memories.filter(m => {
    if (t && m.type !== t) return false;
    if (d && m.decay !== d) return false;
    if (!q) return true;
    return (m.name + ' ' + m.description + ' ' + m.body_excerpt + ' ' + m.tags.join(' ')).toLowerCase().includes(q);
  });
  const cap = 500;
  const display = filtered.slice(0, cap);
  grid.innerHTML = display.map(m => `
    <div class="card" onclick="showMemory('${m.slug.replace(/'/g,"\\'")}')">
      <div class="card-name">${esc(m.name)}</div>
      <div class="card-desc">${esc(m.description)}</div>
      <div class="card-meta">
        <span class="badge type-${m.type}">${esc(m.type)}</span>
        <span class="badge decay-${m.decay}">${esc(m.decay)}</span>
        ${m.tags.slice(0,3).map(t=>`<span class="badge tag">${esc(t)}</span>`).join('')}
      </div>
    </div>
  `).join('');
  resultCount.textContent = filtered.length === display.length
    ? `${filtered.length} results`
    : `${filtered.length} results (showing first ${cap})`;
}
[searchBox, typeFilter, decayFilter].forEach(el => el.addEventListener('input', renderCards));

// ---- Memory modal ----
function showMemory(slug) {
  const m = memoryBySlug[slug];
  if (!m) return;
  const neighbors = [];
  for (const e of DATA.edges) {
    if (e.from === slug && memoryBySlug[e.to]) neighbors.push({dir:'out', type:e.type, slug:e.to, name:memoryBySlug[e.to].name});
    if (e.to === slug && memoryBySlug[e.from]) neighbors.push({dir:'in', type:e.type, slug:e.from, name:memoryBySlug[e.from].name});
  }
  document.getElementById('modal').innerHTML = `
    <h2>${esc(m.name)}</h2>
    <div class="meta-row">
      <span class="badge type-${m.type}">${esc(m.type)}</span>
      <span class="badge decay-${m.decay}">${esc(m.decay)}</span>
      ${m.tags.map(t=>`<span class="badge tag">${esc(t)}</span>`).join('')}
    </div>
    <div class="desc">${esc(m.description)}</div>
    <div class="body">${esc(m.body_excerpt)}${m.body_excerpt.length>=400?'\n\n…':''}</div>
    <div class="path">${esc(m.rel_path)}${m.neo4j_id?' · neo4j_id='+esc(m.neo4j_id):''}</div>
    ${neighbors.length?`<div class="neighbors"><h3>Related (${neighbors.length})</h3>${neighbors.map(n=>`<div>${n.dir==='out'?'→':'←'} <a onclick="showMemory('${n.slug.replace(/'/g,"\\'")}');closeModal()">${esc(n.name)}</a> <span style="color:var(--muted);font-size:11px;">[${esc(n.type)}]</span></div>`).join('')}</div>`:''}
  `;
  document.getElementById('modalBg').classList.add('show');
}
function closeModal() { document.getElementById('modalBg').classList.remove('show'); }
function closeModalIfBg(e) { if (e.target.id==='modalBg') closeModal(); }
document.addEventListener('keydown', e => { if (e.key==='Escape') closeModal(); });

// ---- Stats ----
function renderStats() {
  if (!DATA) return;
  document.getElementById('statCards').innerHTML = `
    <div class="stat-card"><div class="label">Total memories</div><div class="value">${DATA.stats.total.toLocaleString()}</div></div>
    <div class="stat-card"><div class="label">Curated edges</div><div class="value">${(DATA.stats.helix_edge_count||0).toLocaleString()}</div></div>
    <div class="stat-card"><div class="label">Historical edges</div><div class="value">${(DATA.stats.backup_edge_count||0).toLocaleString()}</div></div>
    <div class="stat-card"><div class="label">Active skills</div><div class="value">${DATA.stats.skill_count||0}</div></div>
    <div class="stat-card"><div class="label">Memory types</div><div class="value">${Object.keys(DATA.stats.by_type).length}</div></div>
    <div class="stat-card"><div class="label">Distinct tags</div><div class="value">${DATA.stats.top_tags.length>=30?'30+':DATA.stats.top_tags.length}</div></div>
  `;
  function renderBars(id, entries) {
    const max = Math.max(...entries.map(e=>e[1]));
    document.getElementById(id).innerHTML = entries.map(([name,count])=>`
      <div class="bar-row">
        <div class="name">${esc(name)}</div>
        <div class="bar"><div style="width:${(count/max*100).toFixed(1)}%"></div></div>
        <div class="count">${count}</div>
      </div>
    `).join('');
  }
  renderBars('typeChart', Object.entries(DATA.stats.by_type).sort((a,b)=>b[1]-a[1]));
  renderBars('decayChart', Object.entries(DATA.stats.by_decay).sort((a,b)=>b[1]-a[1]));
  renderBars('tagChart', DATA.stats.top_tags);
}

// ---- Graph ----
const TYPE_COLORS = {
  concept:'#a78bfa', event:'#60a5fa', project:'#4ade80', reference:'#f59e0b',
  feedback:'#f87171', memory:'#6b7280', agent:'#f472b6', entity:'#38bdf8', platform:'#fb923c',
};

function setEdgeMode(mode) {
  edgeMode = mode;
  document.getElementById('btnHelixEdges').classList.toggle('active', mode==='helix');
  document.getElementById('btnAllEdges').classList.toggle('active', mode==='all');
  buildGraph();
}
function toggleSkills()   { showSkills=!showSkills;   document.getElementById('btnShowSkills').classList.toggle('active',showSkills);   buildGraph(); }
function toggleSessions() { showSessions=!showSessions; document.getElementById('btnShowSessions').classList.toggle('active',showSessions); buildGraph(); }

function buildGraph() {
  if (!DATA) return;
  const edges = edgeMode==='helix' ? DATA.helix_edges : DATA.edges;
  const dateFilterActive = tlFrom || tlTo;
  const nodeSet = {};

  // Skills — only shown when no date filter active (they have no dates)
  if (showSkills && DATA.skills && !dateFilterActive) {
    for (const s of DATA.skills) {
      const isBrain = s.role==='brain_region';
      const col = isBrain ? '#00d9a6' : '#f59e0b';
      nodeSet[s.slug] = {
        id:s.slug, label:s.name.length>22?s.name.slice(0,20)+'…':s.name,
        title:s.name+' ['+(isBrain?'brain region':'operating skill')+']\n'+s.description,
        color:{background:col,border:col,highlight:{background:col,border:'#fff'}},
        shadow:{enabled:true,color:col,size:22,x:0,y:0},
        shape:isBrain?'diamond':'star', size:isBrain?18:16,
        font:{color:'#ffffff',size:10,bold:true,strokeWidth:2,strokeColor:'#0d0d0f'},
        group:'skill',
      };
    }
  }

  // When date filter is active: first build the allowed slug set from dated memories
  let allowedSlugs = null;
  if (dateFilterActive) {
    allowedSlugs = new Set();
    let count = 0;
    for (const m of DATA.memories) {
      if (inDateRange(m)) { allowedSlugs.add(m.slug); count++; }
    }
    document.getElementById('tlCount').textContent = count;
  } else {
    document.getElementById('tlCount').textContent = 'all';
  }

  for (const e of edges) {
    for (const slug of [e.from, e.to]) {
      if (nodeSet[slug]) continue;
      const m = memoryBySlug[slug];
      if (!m) continue;
      if (!showSessions && (m.type==='event'||m.type==='session')) continue;
      if (allowedSlugs && !allowedSlugs.has(slug)) continue;
      const col = TYPE_COLORS[m.type]||'#6b7280';
      const dateLabel = m.date ? '\n'+m.date : '';
      nodeSet[slug] = {
        id:slug, label:m.name.length>26?m.name.slice(0,24)+'…':m.name,
        title:m.name+' ['+m.type+']'+dateLabel,
        color:{background:col,border:col,highlight:{background:col,border:'#fff'}},
        shadow:{enabled:true,color:col+'88',size:12,x:0,y:0},
        shape:'dot', size:8,
        font:{color:'rgba(220,221,222,.85)',size:10,strokeWidth:2,strokeColor:'#0d0d0f'},
      };
    }
  }
  const visEdges = [];
  const seen = new Set();
  edges.forEach((e,i) => {
    if (!nodeSet[e.from]||!nodeSet[e.to]) return;
    const key = e.from+'→'+e.to;
    if (seen.has(key)) return;
    seen.add(key);
    visEdges.push({id:i,from:e.from,to:e.to,label:e.type,arrows:'to',
      color:{color:'#30363d',highlight:'#58a6ff'},font:{color:'#6e7681',size:9,strokeWidth:0}});
  });

  const visNodes = Object.values(nodeSet);
  const container = document.getElementById('network');
  const opts = {
    nodes:{shape:'dot',size:7,borderWidth:0,
      font:{color:'rgba(220,221,222,.85)',size:10,face:'system-ui',strokeWidth:2,strokeColor:'#0d0d0f'},
      shadow:{enabled:true,size:18,x:0,y:0}},
    edges:{width:.8,color:{color:'#2a2a3a',highlight:'#7c3aed',hover:'#a78bfa'},
      smooth:{type:'continuous',roundness:.4},font:{size:0},
      arrows:{to:{enabled:true,scaleFactor:.4}}},
    physics:{stabilization:{iterations:400,fit:true},
      barnesHut:{gravitationalConstant:-5000,springLength:160,springConstant:.04,centralGravity:.15,damping:.09}},
    interaction:{hover:true,tooltipDelay:80,zoomView:true,navigationButtons:false},
    background:{color:'#0d0d0f'},
  };
  if (visNetwork) {
    visNetwork.setData({nodes:new vis.DataSet(visNodes), edges:new vis.DataSet(visEdges)});
  } else {
    visNetwork = new vis.Network(container, {nodes:new vis.DataSet(visNodes),edges:new vis.DataSet(visEdges)}, opts);
    visNetwork.on('click', params => {
      if (!params.nodes.length) return;
      const nid = params.nodes[0];
      if (nid.startsWith('skill_')) {
        const s = DATA.skills.find(x=>x.slug===nid);
        if (s) {
          document.getElementById('modal').innerHTML = `
            <h2>${esc(s.name)}</h2>
            <div class="meta-row"><span class="badge type-concept">${esc(s.role.replace('_',' '))}</span></div>
            <div class="desc">${esc(s.description)}</div>
            <div class="path">${esc(s.location)}</div>`;
          document.getElementById('modalBg').classList.add('show');
        }
      } else { showMemory(nid); }
    });
  }
}
function initGraph() { buildGraph(); }

// ---- Dreams ----
function relTime(v) {
  if (!v) return 'unknown';
  const t = typeof v==='number' ? new Date(v*1000) : new Date(v);
  if (isNaN(t)) return 'unknown';
  const s = (Date.now()-t.getTime())/1000;
  if (s<60) return 'just now';
  if (s<3600) return Math.floor(s/60)+'m ago';
  if (s<86400) return Math.floor(s/3600)+'h ago';
  return Math.floor(s/86400)+'d ago';
}

// ---- Diagnostics ----
async function loadDiagnostics() {
  const grid = document.getElementById('diagGrid');
  if (!grid) return;
  grid.innerHTML = '<div style="color:var(--muted);font-size:12px;padding:4px">Checking…</div>';
  try {
    const resp = await fetch('/api/diagnostics');
    const d = await resp.json();
    const items = [
      { key:'ollama',          label:'Ollama (LLM)',     detail: d.ollama?.ok ? (d.ollama.models?.[0] || 'connected') : d.ollama?.error },
      { key:'qdrant',          label:'Qdrant (vectors)', detail: d.qdrant?.ok ? (d.qdrant.collections?.join(', ') || 'connected') : d.qdrant?.error },
      { key:'helix_api',       label:'Helix API',        detail: d.helix_api?.ok ? 'v' + (d.helix_api.version||'?') : d.helix_api?.error },
      { key:'heartbeat',       label:'Heartbeat',        detail: d.heartbeat?.ok ? (d.heartbeat.health_status || 'ok') : d.heartbeat?.error },
      { key:'dreaming_daemon', label:'Dreaming daemon',  detail: d.dreaming_daemon?.ok ? 'found' : 'not found' },
    ];
    grid.innerHTML = items.map(item => {
      const ok = d[item.key]?.ok;
      return `<div class="diag-card ${ok?'ok':'fail'}">
        <div class="svc-name"><div class="svc-dot"></div>${esc(item.label)}</div>
        <div class="svc-detail">${esc(String(item.detail||''))}</div>
      </div>`;
    }).join('');
  } catch (err) {
    grid.innerHTML = `<div style="color:var(--red);font-size:12px">${esc(String(err))}</div>`;
  }
}

// ---- Sleep controls ----
async function setSleepMode(mode) {
  const btn = mode === 'rem' ? document.getElementById('btnIdleRem') : document.getElementById('btnGoodnight');
  btn.disabled = true;
  const origText = btn.textContent;
  btn.textContent = 'Setting…';
  const ds = document.getElementById('dreamStatus');
  try {
    const endpoint = mode === 'rem' ? '/api/heartbeat/idle-rem' : '/api/heartbeat/goodnight';
    const resp = await fetch(endpoint, { method: 'POST' });
    const data = await resp.json();
    ds.className = 'dream-status show success';
    ds.innerHTML = `<b>${esc(data.message)}</b> — heartbeat updated.`;
    if (mode === 'goodnight') {
      // Auto-trigger deep sleep
      setTimeout(() => runDream('deep'), 800);
    }
  } catch (err) {
    ds.className = 'dream-status show error';
    ds.innerHTML = `Failed to set ${mode} mode: ${esc(String(err))}`;
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
}

function renderHeartbeat() {
  const hb = DATA && DATA.heartbeat;
  const c = document.getElementById('dreamsHeartbeat');
  if (!hb) { c.innerHTML='<div class="dream-empty">No heartbeat.json found yet.</div>'; return; }
  const status = hb.health_status||'GREEN';
  c.innerHTML = `<div class="heartbeat">
    <span><span class="label">health</span><span class="health-${esc(status)}">${esc(status)}</span></span>
    <span><span class="label">last deep sleep</span><b>${esc(relTime(hb.last_deep_sleep))}</b></span>
    <span><span class="label">last REM</span><b>${esc(relTime(hb.last_rem))}</b></span>
    <span><span class="label">deep sleeps today</span><b>${hb.deep_sleep_count_today??0}</b></span>
    <span><span class="label">REM today</span><b>${hb.rem_count_today??0}</b></span>
    <span><span class="label">active session</span><b>${hb.active_chat_session?'yes':'no'}</b></span>
  </div>`;
}

const DREAM_MODE_DEFS = [
  { key:'deep',        label:'Deep Sleep',   trigger:'Long idle (>4h) or overflow',        outputs:'Consolidation · GC · topology pass · completed-task reflection',    available:true  },
  { key:'rem',         label:'REM',          trigger:'Short idle (15 min – 4 h)',           outputs:'Generative play · hypotheses · low-priority ASES proposals',         available:true  },
  { key:'synthesis',   label:'Synthesis',    trigger:'Weekly / on-demand',                  outputs:'Cross-session insights · theme extraction · contradictions surfaced', available:false },
  { key:'longitudinal',label:'Longitudinal', trigger:'Monthly / on-demand',                 outputs:'Trajectory analysis · calibration deltas · identity-drift detection', available:false },
  { key:'predictive',  label:'Predictive',   trigger:'Pre-wake (last 30 min before session)',outputs:'Wake-brief · anticipated topics · files · suggested actions',         available:false },
];

function renderDreamModes() {
  const container = document.getElementById('dreamModes');
  container.innerHTML = DREAM_MODE_DEFS.map(m => `
    <div class="dream-mode-card${m.available?' available':''}">
      <div class="mode-header">
        <span class="mode-name">${esc(m.label)}</span>
        ${m.available
          ? `<button class="run-btn" id="btn-${m.key}" onclick="runDream('${m.key}')">Run now</button>`
          : `<button class="run-btn" disabled title="Not yet implemented in daemon">Soon</button>`}
      </div>
      <div class="mode-trigger">Trigger: ${esc(m.trigger)}</div>
      <div class="mode-outputs">${esc(m.outputs)}</div>
      ${!m.available ? `<div class="mode-note">v3 design — daemon implementation pending</div>` : ''}
    </div>
  `).join('');
}

async function runDream(mode) {
  const btn = document.getElementById('btn-' + mode);
  const status = document.getElementById('dreamStatus');
  if (btn) { btn.disabled = true; btn.textContent = 'Running…'; }
  status.className = 'dream-status show running';
  const mdef = DREAM_MODE_DEFS.find(m => m.key === mode);
  status.innerHTML = `Running <b>${esc(mdef?.label || mode)}</b> dream cycle… this may take up to 2 minutes.`;

  try {
    const resp = await fetch('/api/dream/run?mode=' + encodeURIComponent(mode), { method: 'POST' });
    const data = await resp.json();
    if (data.success) {
      status.className = 'dream-status show success';
      status.innerHTML = `<b>${esc(data.label)}</b> complete.${data.stdout ? `<pre>${esc(data.stdout)}</pre>` : ''}`;
      // Refresh data so wake-briefs update
      setTimeout(loadData, 500);
    } else {
      status.className = 'dream-status show error';
      status.innerHTML = `<b>${esc(data.label || mode)}</b> exited with code ${data.exit_code}.`
        + (data.stderr ? `<pre>${esc(data.stderr)}</pre>` : '')
        + (data.stdout ? `<pre>${esc(data.stdout)}</pre>` : '');
    }
  } catch (err) {
    status.className = 'dream-status show error';
    status.innerHTML = `Error: ${esc(String(err))}`;
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Run now'; }
  }
}

function renderDreamsList() {
  const list = document.getElementById('dreamsList');
  if (!DATA || !DATA.wake_briefs.length) {
    list.innerHTML = '<div class="dream-empty">No wake-briefs yet. Run a dream cycle to generate the first one.</div>'; return;
  }
  list.innerHTML = DATA.wake_briefs.map((wb,i) => {
    const headline = wb.headline||'(no headline)';
    const date = (wb._filename||'').replace(/^wake-brief-/,'').replace(/\.json$/,'');
    return `<div class="dream-card" onclick="showDream(${i})">
      <div class="top">
        <span class="date">${esc(date)}</span>
        ${i===0?'<span class="badge latest">latest</span>':''}
        <span class="headline">${esc(headline)}</span>
      </div>
      <div class="meta-row">
        <span><b>${(wb.open_threads||[]).length}</b> open threads</span>
        <span><b>${(wb.surfaced_insights_from_dream||[]).length}</b> surfaced insights</span>
        <span style="color:var(--muted);">${esc(relTime(wb._mtime))}</span>
      </div>
    </div>`;
  }).join('');
}

function showDream(idx) {
  const wb = DATA.wake_briefs[idx];
  if (!wb) return;
  const insights = wb.surfaced_insights_from_dream||[];
  const threads  = wb.open_threads||[];
  const loads    = wb.next_session_suggested_loads||{};
  const gs       = wb.graph_state||{};
  const wakeVoice = wb.wake_voice||{};
  document.getElementById('modal').innerHTML = `
    <h2>${esc(wb._filename||'wake-brief')}</h2>
    <div class="desc"><b>Headline:</b> ${esc(wb.headline||'(none)')}</div>
    ${wakeVoice.first_line_template?`<div style="background:var(--bg);padding:8px 12px;border-left:3px solid var(--accent2);border-radius:0 4px 4px 0;font-style:italic;color:var(--text);margin-bottom:12px;">${esc(wakeVoice.first_line_template)}</div>`:''}
    ${threads.length?`<h3 style="margin:16px 0 8px;color:var(--text);font-size:14px;">Open threads (${threads.length})</h3><div class="body" style="max-height:200px;">${threads.map(t=>'• '+esc(typeof t==='string'?t:(t.summary||JSON.stringify(t)))).join('\n')}</div>`:''}
    ${insights.length?`<h3 style="margin:16px 0 8px;color:var(--text);font-size:14px;">Surfaced insights (${insights.length})</h3><div class="body" style="max-height:240px;">${insights.map(s=>`[${esc(s.type||'?')}, ${esc(s.priority||'?')}] ${esc(s.summary||'')}`).join('\n\n')}</div>`:''}
    ${(loads.always||[]).length||(loads.today_specific||[]).length?`<h3 style="margin:16px 0 8px;color:var(--text);font-size:14px;">Suggested loads</h3><div><b style="color:var(--muted);">Always:</b> ${(loads.always||[]).map(l=>`<span class="badge tag">${esc(l)}</span>`).join(' ')}</div>`:''}
    ${Object.keys(gs).length?`<h3 style="margin:16px 0 8px;color:var(--text);font-size:14px;">Graph state</h3><div class="body">${Object.entries(gs).map(([k,v])=>`${esc(k)}: ${esc(typeof v==='object'?JSON.stringify(v):String(v))}`).join('\n')}</div>`:''}
    <div class="path">${esc('dreams/'+(wb._filename||''))}</div>`;
  document.getElementById('modalBg').classList.add('show');
}

// ---- Timeline date filter ----
let tlFrom = '';
let tlTo   = '';

function onDateFilter() {
  tlFrom = document.getElementById('tlFrom').value;
  tlTo   = document.getElementById('tlTo').value;
  buildGraph();
}

function resetDateFilter() {
  tlFrom = ''; tlTo = '';
  document.getElementById('tlFrom').value = '';
  document.getElementById('tlTo').value   = '';
  buildGraph();
}

function initDateFilter() {
  if (!DATA) return;
  // Set default range to min/max dates present in memories
  const dates = DATA.memories.map(m => m.date).filter(d => d && d.length >= 7).sort();
  if (dates.length) {
    document.getElementById('tlFrom').value = '';
    document.getElementById('tlTo').value   = '';
    document.getElementById('tlFrom').min = dates[0];
    document.getElementById('tlFrom').max = dates[dates.length - 1];
    document.getElementById('tlTo').min   = dates[0];
    document.getElementById('tlTo').max   = dates[dates.length - 1];
  }
}

function inDateRange(m) {
  if (!tlFrom && !tlTo) return true;
  const d = m.date || '';
  if (!d) return false;
  if (tlFrom && d < tlFrom) return false;
  if (tlTo   && d > tlTo)   return false;
  return true;
}

// ---- Boot ----
loadData();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="info")
