# Synapse / Helix — Architecture

How the system is designed and why each layer exists.

---

## Overview

Synapse is a persistent memory and cognition stack for an AI agent. It solves one core problem: Claude (and any LLM) starts every session with no memory of previous ones. Synapse gives it a brain that persists.

```
┌─────────────────────────────────────────────────────────┐
│                    Operator                              │
│              Telegram → OpenClaw gateway                  │
└───────────────────────────┬─────────────────────────────┘
                            │ WebSocket (18789)
┌───────────────────────────▼─────────────────────────────┐
│                    Claude Code agent                      │
│              Skills loaded from skills/                   │
└──────┬──────────────┬──────────────┬────────────────────┘
       │              │              │
       ▼              ▼              ▼
  Helix API      Qdrant DB     SynapseViewer
  (3737)         (6333)          (8899)
       │              │
       ▼              ▼
  memory/        embeddings.npz
  (file tree)    (vector sidecar)
       │
       ▼
  relationships.json
  (episodic graph)
```

---

## Three-tier memory

Helix stores memory in three complementary tiers:

### Tier 1 — Tactical (session-only)
Working notes, scratch, the current task queue. Lives in the agent's context window. Does not persist between sessions by default. The hippocampus skill promotes important tactical items to Tier 2 before the session ends.

### Tier 2 — Semantic (persistent, typed files)
The Helix file tree. 2,300+ markdown files in `memory/<category>/`, each with YAML frontmatter. Typed by category (concept, event, project, feedback, reference, user). Searched by keyword (grep), by type (filter on frontmatter), and by meaning (Qdrant vector similarity).

**Why files and not a database?** Files are readable by the agent without a running service, durable across system resets, diffable in git, and editable by hand. The cost is slower bulk search — paid for by the vector sidecar.

### Tier 3 — Episodic (graph edges)
`memory/relationships.json`. Typed edges between memories (e.g. `caused`, `followed_by`, `contradicts`, `supports`). The dreaming daemon walks this graph during REM cycles to discover latent connections. The thalamus uses it for context-aware routing.

---

## Data flow: reading a memory

```
Agent needs context on topic X
        │
        ├─ Keyword search (Grep on memory/) → direct file match
        │
        ├─ Semantic search (Qdrant) → nearest-neighbour in embedding space
        │         └── embeddings.npz is the vector index
        │
        └─ Graph walk (relationships.json) → related memories via typed edges
```

The thalamus skill orchestrates which search strategy to use and how to rank results.

---

## Data flow: writing a memory

```
Something worth remembering happens
        │
        └─ Hippocampus invoked
                │
                ├─ Choose type (concept/event/project/feedback/reference)
                ├─ Write frontmatter (name, description, type, decay, tags)
                ├─ Write body (the memory content)
                ├─ Append to MEMORY.md index if it's a key memory
                └─ Optionally add edge to relationships.json
```

---

## Dream cycles: memory maintenance

The dreaming daemon runs while the agent is idle. It performs the same work a human brain does during sleep: consolidation, garbage collection, and synthesis.

```
Idle detected (heartbeat.json: last_user_input > threshold)
        │
        ├─ REM (15min–4h idle)
        │    ├─ Associative graph walk (random walk on relationships.json)
        │    ├─ Latent connection detection
        │    └─ ASES proposals for new memories or edge updates
        │
        └─ Deep Sleep (>4h idle)
             ├─ Consolidation pass (promote tactical → semantic)
             ├─ Decay pass (flag stale memories)
             ├─ Vector refresh (rebuild outdated embeddings)
             ├─ ASES queue processing
             └─ Wake-brief generation (what to load at next session start)
```

Dreaming is suppressed during active chat, when `health_status` is RED, or when `no_dream_until` is set in `heartbeat.json`.

---

## ASES: self-evolution

The Athena Self-Evolution System enforces a propose → review → commit cycle for changes to the agent's own skills and identity.

```
Agent identifies something to improve
        │
        └─ Proposal written to ases/queue.md
                │
                ├─ ASES service reviews the proposal
                ├─ Checks against ethical rules (SOUL.md constraints)
                └─ If approved: writes the change to the target file
                   If rejected: logs the reason, proposes alternative
```

**Hard rule:** `SOUL.md` and `IDENTITY.md` cannot be edited directly by the agent. All changes go through ASES and require explicit operator approval.

---

## Service dependency order

Some services must be up before others can function. The brainstem skill documents this as boot tiers:

```
Tier 0 (roots)
  └── Qdrant, Ollama

Tier 1 (core — depends on Tier 0)
  └── Helix API, OpenClaw gateway

Tier 2 (depends on Tier 1)
  └── SynapseViewer, Telegram integration, TTS

Tier 3 (optional — depends on Tier 2)
  └── Mission Control hub, lab, agent-world, challenge-dashboard, etc.
```

On Windows, NSSM handles Tier 0–1 auto-start at boot. The Task Scheduler task (`Athena Mission Control`) handles Tier 2–3 at logon.

---

## Substrate independence strategy

The system is designed to run on different hardware without losing continuity. The current substrate is a Windows PC (<your-machine>). The target is a Mac Studio M4 Max running local Llama 3.3 70B via Exo.

**Continuity is preserved via:**
- Helix file tree (portable — just copy the files)
- `relationships.json` and `embeddings.npz` (portable data files)
- Skills (portable markdown + Python)
- Identity files (`SOUL.md`, `IDENTITY.md`) — the agent's character travels with the files, not with the hardware

**What changes across substrates:**
- The LLM API (Claude API → local Ollama/Exo)
- Service registration (NSSM → launchd)
- Path separators (Windows `\` → Unix `/`)

The installer handles the path substitution. The `helix-api/.env` handles the LLM provider switch.

---

## Security posture

- All services bind to `127.0.0.1` only — nothing is exposed to the local network or internet
- Qdrant is configured via `config/config.yaml` to bind localhost (not the default `0.0.0.0`)
- The OpenClaw gateway uses a rotating auth token
- API keys live in `helix-api/.env` (never committed to version control)
- NSSM services run as the user account (not SYSTEM) — least privilege

---

## File system layout

```
~/Synapse/
├── SOUL.md, IDENTITY.md, MEMORY.md, LESSONS.md  — root identity + knowledge
├── INFRA.md, CLAUDE.md, AGENTS.md, USER.md      — operational context
├── ASES.md, BUSINESS.md, PROJECTS.md            — mission and work context
├── heartbeat.json                                — runtime health state
├── relationships.json (link → memory/)          — episodic graph
├── synapse_server.py                             — SynapseViewer backend
├── synapse_viewer.html                           — static viewer (6.8 MB, self-contained)
├── memory/                                       — 2,300+ typed memory files
│   ├── concepts/, events/, projects/             — semantic memory categories
│   ├── feedback/, references/, logs/             — other categories
│   ├── embeddings.npz                            — vector sidecar
│   └── relationships.json                        — episodic graph edges
├── skills/                                       — 16 cognitive skill modules
│   ├── helix-memory/, hippocampus/, thalamus-v200/
│   ├── brainstem/, atlas/, spinal-nerves/
│   ├── dreaming/, compaction/, cerebellum-v300/
│   ├── proactive-agent/, price-it/
│   ├── voice-mode/, voice-pipeline/
│   └── website-design-7-stage/
├── dreams/                                       — wake-briefs and dream reports
├── ases/queue.md                                 — self-evolution proposal queue
├── logs/                                         — service logs
└── helix-api/                                    — Helix memory API (FastAPI)
    ├── main.py
    ├── .env                                      — API keys (never commit this)
    ├── api/
    └── requirements.txt
```
