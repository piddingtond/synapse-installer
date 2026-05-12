# Synapse / Helix — Components Reference

Every skill, service, script, and config file explained. Organised by layer.

> **What Synapse ships vs what you supply:**
>
> - **Synapse ships:** Qdrant, Helix API (port 3737), SynapseViewer (port 8899), all cognitive skills (atlas, brainstem, hippocampus, dreaming, spinal-nerves, compaction, cerebellum, thalamus, helix-memory), ASES service, voice-pipeline plumbing, migration tooling.
> - **You supply:** OpenClaw gateway, Mission Control Hub, any project-specific services (dashboards, bots, APIs), your identity files (SOUL.md, IDENTITY.md, USER.md), your project memories, and your `references/services.json` catalogue.
>
> Paths shown as `${WORKSPACE_ROOT}` are replaced by your actual workspace root during install.

---

## Layer 0 — Services (always-running processes)

These run in the background and must be up for the rest of the system to work.

### Qdrant (port 6333)
Vector database. Stores and searches the semantic embeddings sidecar (`memory/embeddings.npz`). Used for similarity search across memories when the agent needs to find related concepts without reading every file.

- **Exe:** `qdrant.exe` (Windows) / `qdrant` (Mac)
- **Config:** `config/config.yaml` — must bind to `127.0.0.1` only, never `0.0.0.0`
- **Windows service:** NSSM service named `Qdrant` (auto-start, survives reboot)
- **Mac:** launchd agent or manual start
- **Health endpoint:** `GET http://127.0.0.1:6333/healthz`

### Helix API (port 3737)
FastAPI memory backend. Handles read/write operations on the Helix file tree, ASES queue processing, and multi-provider LLM routing.

- **Entry point:** `helix-api/main.py`
- **Config:** `helix-api/.env` (copy from `.env.template`, add API keys)
- **Windows service:** NSSM service named `Helix`
- **Mac:** launchd agent
- **Health endpoint:** `GET http://127.0.0.1:3737/health`
- **Key routers:** agent, ases, chat, files, health, memory, telegram, vault, ws (WebSocket)

### SynapseViewer (port 8899)
Live FastAPI server for the memory graph dashboard. Serves `synapse_viewer.html` and provides the `/api/data` endpoint with fresh Helix data. Also controls dream triggers and diagnostics.

- **Entry point:** `synapse_server.py`
- **Windows service:** NSSM service named `SynapseViewer`
- **Mac:** launchd agent
- **Health endpoint:** `GET http://127.0.0.1:8899/health`
- **Dashboard URL:** `http://127.0.0.1:8899`
- **Viewer tabs:** Browse (filterable memory cards), Stats (charts by type/decay/tags), Graph (force-directed network), Dreams (controls + diagnostics)

### OpenClaw Gateway (port 18789)
WebSocket gateway that connects Telegram messages to the Claude Code agent session. Not part of this installer — installed separately. Athena's "ears and mouth".

- **Runs:** manually or via start_all.bat
- **Bind:** loopback only (127.0.0.1)
- **Auth:** rotating token (managed by OpenClaw)

### Mission Control Hub (port 5000)
Main dashboard for all sub-projects and services. Python FastAPI app.

- **Location:** `${WORKSPACE_ROOT}/hub/hub_server.py`
- **Started by:** `start_all.bat`
- **User-supplied:** this service is not part of the Synapse installer. Add it to `references/services.json` if you have it.

---

## Layer 1 — Startup orchestration

### start_all.bat (Windows)
The system-wide launcher. Kills any existing processes on reserved ports, then starts each service in order with delays between them.

- **Location:** `${WORKSPACE_ROOT}/scripts/start_all.bat`
- **Registered as:** Windows Scheduled Task (runs at logon, highest privilege) — name it to suit your setup
- **What it starts (Synapse ships):** Qdrant (6333), Helix API (3737), SynapseViewer (8899), ASES service, process guard
- **What it starts (user-supplied):** any additional services the operator has configured — Mission Control hub, project dashboards, TTS services, agent-world, etc. Add entries to `references/services.json`
- **Note:** Opens a health check on start and verifies core ports with a PowerShell health check

### start-synapse.bat / start-synapse.sh
Lighter startup helper created by the installer. Starts only Helix API (3737) and SynapseViewer (8899). Used when Mission Control is not needed — e.g. on a Mac that only runs the memory stack.

---

## Layer 2 — Memory system (Helix)

### memory/ (file tree)
2,300+ typed markdown files organised by category. Each file has YAML frontmatter declaring its type, decay rate, tags, and relationships.

**Categories:**
| Folder | Contents |
|---|---|
| `concepts/` | Reusable ideas, patterns, principles (~514 files) |
| `events/` | Timestamped event records (~801 files) |
| `projects/` | Project-specific memory (~121 files) |
| `feedback/` | Feedback and correction records |
| `references/` | External pointers and reference materials |
| `logs/` | Daily session logs |
| `user/`, `users/` | User-specific data |
| `_consolidated/` | Internal graph consolidation outputs |
| `_graph_health/` | Health check snapshots |
| `_heartbeat/` | Heartbeat monitoring records |
| `spinal-nerves/` | Sensor diagnostic logs |

**Frontmatter schema:**
```yaml
---
name: Human-readable memory name
description: One-line description used for relevance matching
type: concept | event | project | feedback | reference | user
decay: fast | slow | permanent
tags:
  - tag1
  - tag2
related:
  - id: <slug>
    score: 0.75
related_updated_at: 2026-05-12T05:24:54Z
---
```

### memory/relationships.json
Episodic graph. Stores typed edges between memories (e.g. `caused`, `followed_by`, `contradicts`). Used by the dreaming daemon for graph walks and by the thalamus for context-aware routing.

```json
{
  "schema_version": 1,
  "description": "Episodic memory graph edges",
  "edges": [
    { "from": "<slug>", "to": "<slug>", "type": "edge_type" }
  ]
}
```

As of 2026-05-12: 1,515 nodes, 4,455 edges.

### memory/embeddings.npz
Numpy archive of semantic vectors for all memory files. Model: `all-MiniLM-L6-v2` (384 dimensions). Used by Qdrant for similarity search. Rebuilt by `skills/migration/build_embeddings_sidecar.py`.

### heartbeat.json
Runtime health state. Updated by the gateway and dreaming daemon. Fields include: timestamps (last user input, last skill call), active background tasks, dream cycle counts, `health_status` (GREEN/AMBER/RED), dream suppression window.

---

## Layer 3 — Cognitive skills

Skills live in `skills/<name>/SKILL.md`. Some have supporting Python scripts and reference files.

### atlas
System map. Invoked at session start for orientation — maps all drives, ports, services, and file paths. Read before any task to avoid working blind.

### brainstem
Service orchestration layer. Owns a catalogue of every service (`skills/brainstem/references/services.json`). Provides structured start/stop/healthcheck operations with dependency ordering and boot tiers. Replaces the one-shot start_all.bat approach for fine-grained control.

**Boot tiers:**
- Tier 0 (roots): Qdrant, Ollama
- Tier 1 (core): Helix API, OpenClaw gateway
- Tier 2 (depends on core): SynapseViewer, Telegram, TTS
- Tier 3 (optional): Mission Control hub, lab, agent-world, etc.

### cerebellum-v300
Procedural memory and motor control. Checks whether a motor program (stored procedure) exists for a task before executing it. Reduces redundant reasoning on repeated tasks. Has timing prediction and error-recovery sub-routines.

### compaction
Active session context compression. Extracts high-signal memories from a long session and promotes them to Helix before the context window is recycled. Counterpart to dreaming (which runs idle).

### dreaming
Cognitive maintenance system. Five modes:
- **Deep Sleep** (idle >4h): consolidation, decay pass, vector refresh, ASES processing, wake-brief generation
- **REM** (idle 15min–4h): associative walks, hypothesis generation, latent-connection discovery
- **Synthesis**: weekly theme detection and pattern extraction
- **Longitudinal**: monthly trajectory and identity drift analysis
- **Predictive**: pre-wake wake-brief generation

Suppressed during active chat, health RED, or when `no_dream_until` is set. Outputs: wake-briefs in `dreams/`, memory writes in `memory/`, edges in `relationships.json`, proposals in `ases/queue.md`.

**Supporting scripts:** `dreaming_daemon.py`, `contradiction_detector.py`, `wake_brief.py`, `mood_enum.py`

### helix-memory
Memory write/read protocol. Documents the three-tier architecture (tactical/semantic/episodic), frontmatter schema, MEMORY.md index discipline, and session bootstrap procedure.

**Supporting scripts:** `bootstrap_loader.py`, `boot_validator.py`

### hippocampus
Memory consolidation protocol. Governs how working-memory notes are promoted to typed Helix files. The write-path skill — invoked whenever a new memory needs to be persisted.

### price-it
Pricing analyst. Researches comparable sale prices on the web (eBay sold, Mercari, Poshmark, Etsy, Amazon) and recommends a single listing price with reasoning. Handles physical goods, digital assets, and agent skills on Claw Hub.

**References:** `restricted-and-counterfeit.md`, `agent-skill-pricing.md`, `condition-and-adjustments.md`, `marketplace-playbooks.md`

### proactive-agent
Transforms the agent from a task-follower to a proactive partner. Implements the WAL Protocol (Watch, Anticipate, Lead), Working Buffer for parallel context threads, and autonomous-loop patterns.

### spinal-nerves
Continuous fault-finding and repair. Proprioception for the full stack — monitors services, disk health, port bindings, and memory graph integrity. Runs sensor checks and can trigger self-repair routines.

**Supporting scripts:** `sensors.py`, `runner.py`, `attach.py`  
**Config:** `config.json`

### thalamus-v200
Central sensory relay. Routes all memory and context operations — decides what to load, what to ignore, and what to promote. The gatekeeper between raw input and Helix writes.

### voice-mode
Behavioural layer for voice output. Ensures the agent uses its voice (edge-TTS → Telegram audio) instead of drifting back to text after a few exchanges. Owns the voice state machine.

**Supporting:** `voice.py`, `state.json`

### voice-pipeline
Wire-level implementation: edge-TTS → audio file → Telegram voice message.

**Supporting:** `send_voice.py`

### website-design-7-stage
A senior designer-engineer's deliberate 7-stage thinking process for website work, code, and high-autonomy L4 agent tasks.

### migration (archived)
The Neo4j → Helix migration tooling used on 2026-05-07. Complete — not needed for fresh installs. Contains the Python scripts that exported 6,044 Neo4j nodes and imported them as typed Helix files.

---

## Layer 4 — Identity and configuration files

These live at the workspace root and define who the agent is.

| File | Purpose |
|---|---|
| `SOUL.md` | Core values, drives, emotional baseline, voice |
| `IDENTITY.md` | Current name, mission, relationships, capabilities, boundaries |
| `MEMORY.md` | Master memory index (≤200 lines — entries past this are invisible) |
| `LESSONS.md` | Distilled engineering and operational wisdom |
| `INFRA.md` | Drives, ports, services, hardware map |
| `AGENTS.md` | Sub-agent registry and conventions |
| `USER.md` | About the operator |
| `ASES.md` | Self-evolution protocol and rules |
| `BUSINESS.md` | Mission, products, revenue context |
| `PROJECTS.md` | Project status index |
| `CLAUDE.md` | Auto-generated Helix bridge — loaded by Claude Code at session start |
| `MEMORY-schema.md` | Canonical schema for all memory types |
| `TOOLS.md` | Environment-specific tool notes |
| `HEARTBEAT.md` | Heartbeat protocol documentation |
| `MEMBOOT.md` | Auto-generated wake-up template |
| `VectorSearch.md` | Vector search how-to |

---

## Layer 5 — ASES (self-evolution)

The Athena Self-Evolution System. An agent proposes changes to its own skills, lessons, or identity files through a structured queue. Changes are never written directly to `SOUL.md` or `IDENTITY.md` — they go through the propose → review → commit cycle.

- **Queue:** `ases/queue.md`
- **Service:** `${WORKSPACE_ROOT}/athena-self-evolution/ases_service.py` (started by start_all.bat)
- **Guard:** `process_guard.py` (watches ASES and restarts it if it crashes)

---

## Summary table

| Component | Type | Port | Platform | Auto-start |
|---|---|---|---|---|
| Qdrant | Service | 6333 | Win+Mac | NSSM (Win) / launchd (Mac) |
| Helix API | Service | 3737 | Win+Mac | NSSM (Win) / launchd (Mac) |
| SynapseViewer | Service | 8899 | Win+Mac | NSSM (Win) / launchd (Mac) |
| OpenClaw gateway | Service | 18789 | Win+Mac | Manual / start_all.bat |
| Mission Control hub | Service | 5000 | Win | start_all.bat (Task Scheduler) — **user-supplied** |
| Helix memory | Data layer | — | Win+Mac | File system |
| Skills | Skill files | — | Win+Mac | Loaded on demand |
| Dreaming daemon | Background | — | Win+Mac | start_all.bat / ASES service |
| ASES service | Background | — | Win | start_all.bat |
