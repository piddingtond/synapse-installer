# Synapse Workspace

This is the Synapse AI memory workspace. All session-level configuration lives here.

## Workspace path

`{{WORKSPACE}}`  
_(This placeholder is replaced with your actual path during install.)_

## Skills

Skills live in `{{WORKSPACE}}/skills/`. Each subdirectory with a `SKILL.md` is a loadable skill module.

Active skills:

| Skill | Purpose |
|---|---|
| `brainstem` | Service orchestration — start, stop, healthcheck all services |
| `dreaming` | Cognitive maintenance cycles (Deep Sleep, REM, Synthesis, Longitudinal, Predictive) |
| `thalamus` | Memory relay — route queries to Helix, Qdrant, or context |
| `hippocampus` | Memory write protocol — consolidate working memory into Helix |
| `cerebellum` | Procedural memory — wired-in motor programs for common tasks |
| `compaction` | Context compression — active session signal extraction |
| `spinal-nerves` | Fault detection and repair — proprioception for the whole system |
| `atlas` | System map — orientation at session start |
| `proactive-agent` | Anticipatory actions, WAL protocol, autonomous crons |
| `helix-memory` | Helix file tree memory operations |
| `hippocampus` | Long-term memory consolidation |

## Session startup checklist

At the start of every session:
1. Load Atlas (`/atlas`) for system orientation.
2. Load Brainstem (`/brainstem`) and check all services are running.
3. Check `heartbeat.json` — if deep sleep or REM threshold met, offer to run a dream cycle.

## Services

| Service | Port | Start command |
|---|---|---|
| Synapse viewer/server | 8899 | `uvicorn synapse_server:app --host 127.0.0.1 --port 8899` |
| Helix API | 3737 | `uvicorn main:app --host 127.0.0.1 --port 3737` (from `helix-api/`) |
| Ollama | 11434 | `ollama serve` |
| Qdrant | 6333 | `docker run -p 6333:6333 qdrant/qdrant` |

Full catalogue: `skills/brainstem/references/services.json`

## Memory system

- **Long-term memory**: `memory/` — Helix typed markdown files (concepts, events, projects, feedbacks, references)
- **Memory index**: `MEMORY.md` — auto-updated index of all memories
- **Relationships**: `memory/relationships.json` — knowledge graph edges
- **Heartbeat**: `heartbeat.json` — runtime state (idle timers, dream counts, health)
- **ASES queue**: `ases/queue.md` — pending self-evolution proposals

## Identity files

| File | Purpose |
|---|---|
| `SOUL.md` | Core values and personality — edit to shape character |
| `IDENTITY.md` | Current name, mission, active collaborators — update when focus changes |

## Dream cycles

Run via: `python skills/dreaming/dreaming_daemon.py once --workspace {{WORKSPACE}} --force --cycle {deep|rem}`

Or trigger from the Synapse Viewer at http://127.0.0.1:8899.
