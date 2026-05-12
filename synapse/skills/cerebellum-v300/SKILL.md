---
name: cerebellum
metadata:
  version: "300"
description: >
  Athena's procedural memory and motor control layer — the Cerebellum v300. Invoke BEFORE
  the Thalamus for any task. The Cerebellum checks whether a motor program or wired-in skill
  exists for the incoming task and executes it directly, bypassing the full Thalamus routing
  overhead. Use for: running known procedures on autopilot, invoking installed skills and
  skill packs, executing repeated workflows without conscious deliberation, real-time error
  correction during execution, coordinating timing between neo4j / vector search / membot /
  ASES / Thalamus, predictive staging of next operations, predicting errors before they
  occur, composing motor programs into bigger flows, and promoting frequently-repeated
  Thalamus operations into permanent automation. The Cerebellum handles everything Athena
  already knows how to do; the Thalamus handles everything she doesn't yet. Always check
  here first.
---

# The Cerebellum v300 — Adaptive Procedural Memory

> *"The cerebellum does not think. It has already thought. It acts."*

In biological systems, the cerebellum runs in parallel to conscious thought. It doesn't deliberate — it executes. The skilled pianist doesn't think about each finger; the experienced surgeon doesn't consciously plan each incision.

Athena's Cerebellum is the same principle. Everything she has done enough times, in enough contexts, with enough success, gets wired in here. It runs first, fast, and without overhead.

**v300** adds adaptive behaviour: the Cerebellum doesn't just execute — it tunes its timing, predicts errors before they occur, composes programs into bigger flows, and learns from every execution.

This file is the high-level overview. Phase details live in `references/`.

---

## Architecture overview

```
INCOMING TASK / SIGNAL
         │
         ▼
┌─────────────────────────┐
│  Phase 0  Predictive    │  ← anticipate next call before it arrives
│           Staging       │
└─────────────────────────┘
         │
         ▼
┌─────────────────────────┐
│  Phase 1  Capability    │  ← do I know how to do this?
│           Check         │
└─────────────────────────┘
   │ yes          │ no
   ▼              ▼
┌──────────┐  Hand off to Thalamus
│ Phase 2  │
│ Compose  │  ← single program OR composed flow?
└──────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 3  Parallel      │  ← run concurrent streams when safe
│           Motor Streams │
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 4  Error         │  ← anticipate likely failures
│           Prediction    │
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 5  Execution     │  ← run, with adaptive timing
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 6  Micro-        │  ← per-execution refinement
│           Learning Loop │
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 7  Execution     │  ← long-horizon pattern detection
│           History Mining│
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 8  Context-      │  ← confidence varies with context
│           Sensitive     │
│           Confidence    │
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 9  Program       │  ← versions of a program coexist
│           Versioning    │
└─────────────────────────┘
   │
   ▼
┌─────────────────────────┐
│  Phase 10 Graceful      │  ← step down through fallbacks
│           Degradation   │  on partial failure
└─────────────────────────┘
   │
   ▼
RESULT — written to history feed for Phase 7
```

Phases run in order. Most tasks complete by Phase 5; Phases 6-10 are calibration/learning that runs after every execution.

---

## Phases (high-level)

### Phase 0 — Predictive Staging
Anticipate the next likely call based on recent context. Pre-warm caches, pre-fetch dependencies, pre-load relevant programs. Reduces cold-start latency.
- Detail: [`references/predictive-staging.md`](references/predictive-staging.md)

### Phase 1 — Capability Check (with history weighting)
Match the incoming task against the skill registry. Use history weighting: programs that succeeded recently with similar context score higher.
- If no match → hand off to Thalamus.
- Detail: [`references/skill-registry.md`](references/skill-registry.md)

### Phase 2 — Program Composition
A task may require a sequence of programs, not just one. Decide: single program, or compose? Compose lazily — don't materialise the full plan until needed.
- Detail: [`references/program-composition.md`](references/program-composition.md)

### Phase 3 — Parallel Motor Stream Manager
When programs are independent (no data dependency), run them in parallel. Manager tracks streams, joins outputs, handles failures.
- Detail: in [`SKILL-full.md`](SKILL-full.md) Phase 3 (extraction pending)

### Phase 4 — Error Prediction
Before execution, predict the likely failure modes for *this* program in *this* context. Stage mitigations.
- Detail: [`references/error-prediction.md`](references/error-prediction.md)

### Phase 5 — Execution Engine (adaptive timing)
Run the program. Use adaptive timing — track p50/p95/p99 per step and adjust waits. The static-timing v1 engine is replaced.
- Detail: [`references/adaptive-timing.md`](references/adaptive-timing.md)
- Real-time error correction during execution: [`references/error-correction.md`](references/error-correction.md)

### Phase 6 — Micro-Learning Loop
After every execution: tune parameter bindings, update step timing, adjust confidence, refine trigger phrases. Maximum 2–3 field updates per execution. Refinements logged to the program's `.prog` file under a `refinements:` section.
- Detail: in [`SKILL-full.md`](SKILL-full.md) Phase 6 (extraction pending)

### Phase 7 — Execution History Mining
Long-horizon: scan recent execution traces for patterns worth promoting (a recurring sequence becomes a candidate composed program; a recurring fallback path gets the primary path updated).
- Reads: cerebellum/history-mining-feed.jsonl (populated by compaction).
- Outputs: skill-promotion candidates → ASES queue.
- Detail: [`SKILL-full.md`](SKILL-full.md) Phase 7 + [`references/skill-promotion.md`](references/skill-promotion.md) for promotion criteria.

### Phase 8 — Context-Sensitive Confidence
A program's confidence is not a single number. It varies by context (time of day, active project, source channel). Track per-(program, context) success rates.
- Detail: in [`SKILL-full.md`](SKILL-full.md) Phase 8 (extraction pending)

### Phase 9 — Program Versioning
Multiple versions of a program can coexist. v1 is stable; v2 is being calibrated. Calls go to v2 with low traffic until confidence rises, then promote.
- Detail: in [`SKILL-full.md`](SKILL-full.md) Phase 9 (extraction pending)

### Phase 10 — Graceful Degradation Choreography
On partial failure (e.g., one of three parallel streams errored), don't abort the whole flow. Step through configured fallbacks. Always return *something*, even if degraded.
- Detail: [`SKILL-full.md`](SKILL-full.md) Phase 10 + [`references/coordination-layer.md`](references/coordination-layer.md)

---

## Layer coordination

The Cerebellum coordinates timing across:
- **Neo4j** — graph queries, fact retrieval
- **Vector search** — semantic recall
- **MemBoot / Mem Palace** — context loading at session start
- **ASES** — proposal queue processing
- **Thalamus** — when capability check fails and the task escalates
- **Compaction & Dreaming** — Phase 7 reads compaction's history feed; Phase 6 emits to dreaming's R1 reflection

Detail: [`references/coordination-layer.md`](references/coordination-layer.md)

---

## Motor programs

A program is a `.prog` file in `programs/` with frontmatter (id, name, version, status, triggers, pattern, parameters, steps, stats). The Cerebellum loads programs at startup, indexes by trigger phrase + pattern + capability tag.

- Sample programs and the program format: [`references/motor-programs.md`](references/motor-programs.md)
- Skill promotion (when does a Thalamus operation become a program): [`references/skill-promotion.md`](references/skill-promotion.md)
- Skill registry queries: [`references/skill-registry.md`](references/skill-registry.md)

---

## Updated system files

The Cerebellum reads/writes these system files:

| File | Read | Write | Purpose |
|---|---|---|---|
| `cerebellum/programs/*.prog` | always | rare (via ASES) | program definitions |
| `cerebellum/registry.json` | always | always | live skill index |
| `cerebellum/history-mining-feed.jsonl` | Phase 7 | append (by compaction) | execution traces |
| `cerebellum/refinements.log` | Phase 6 | append | per-execution refinements |
| `cerebellum/timing-models/*.json` | Phase 5 | update | adaptive timing per program |
| `ases/queue.md` | rare | append | promotion proposals |

---

## Reference Files

- [`references/adaptive-timing.md`](references/adaptive-timing.md) — Phase 5 timing model
- [`references/coordination-layer.md`](references/coordination-layer.md) — cross-layer coordination
- [`references/error-correction.md`](references/error-correction.md) — Phase 5 mid-execution recovery
- [`references/error-prediction.md`](references/error-prediction.md) — Phase 4 anticipation
- [`references/motor-programs.md`](references/motor-programs.md) — `.prog` format and seed programs
- [`references/predictive-staging.md`](references/predictive-staging.md) — Phase 0 pre-warming
- [`references/program-composition.md`](references/program-composition.md) — Phase 2 composition rules
- [`references/skill-promotion.md`](references/skill-promotion.md) — Phase 7 promotion criteria
- [`references/skill-registry.md`](references/skill-registry.md) — Phase 1 capability check

Phases 3, 6, 8, 9 currently keep their detail in [`SKILL-full.md`](SKILL-full.md) until per-phase reference files are extracted. Treat `SKILL-full.md` as the authoritative source for those phases.

---

## External pointers

- [`/skills/thalamus-v200/SKILL.md`](../thalamus-v200/SKILL.md) — sister cognitive layer (sensory routing)
- [`/skills/dreaming/SKILL.md`](../dreaming/SKILL.md) — Phase 6 micro-learning emits to dreaming's R1 reflection; Phase 7 mining feeds dream cycles
- [`/skills/compaction/SKILL.md`](../compaction/SKILL.md) — populates the Phase 7 history-mining feed
- [`/skills/helix-memory/SKILL.md`](../helix-memory/SKILL.md) — three-tier memory; cerebellum execution traces become tactical-tier artifacts
- [`/ASES.md`](../../ASES.md) — proposal queue protocol for skill promotion

---

*The Cerebellum is the doing layer. The Thalamus is the deciding layer. Together they're how Athena acts in the world.*
