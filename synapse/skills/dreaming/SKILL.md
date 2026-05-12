---
name: dreaming
metadata:
  version: "3"
  evolved-from: "v2 (2026-05-09 morning) — mood/emotional/relational tracking cut per the operator's call"
  current-as-of: 2026-05-09
description: >
  Athena's dreaming system — cognitive maintenance, synthesis, and prediction. Runs idle.
  Five dream modes (Deep Sleep, REM, Synthesis, Longitudinal, Predictive) each with a
  different cadence and purpose. Reads not just the graph but the actual conversations,
  daily logs, saved comments and voice transcripts so patterns living in the language
  get surfaced. Synthesises across days/weeks/months. Predicts what the operator will likely
  return to and prepares for it. Produces a function-driven wake-brief (open threads,
  anticipated topics, files-to-preload, anomalies — no theatrical "mood" claims).
  v3 cut the mood/emotional/relational tracking from v2 because it never translated to
  actual behaviour change. State snapshots stay, focused on actionable signals only.
  Dreams are not optional — a system that never dreams becomes brittle.
---

# Dreaming v3 — Maintenance, Synthesis, Prediction (no theatre)

> *"v2 tried to track mood. Machines don't have mood (yet). v3 tracks what actually changes behaviour."*

v2 added five modes and rich reflection. The mood / emotional / relational layer was theatrical — it never translated to actual behaviour change, just got written to a JSON file and ignored. v3 cuts it. Same five modes, same ingestion lanes, same outputs, but state snapshots focus only on signals that demonstrably drive behaviour: open threads, project arc, what's pending, what the operator asked for last, anticipated topics.

If we want emotional/relational tracking later, we'll re-add it as **measured preferences that change replies** — not as decorative state. For now, it's not here.

---

## What changed from v2 → v3

| | v2 had | v3 has |
|---|---|---|
| State snapshot fields | mood, energy, focus_pattern, trust_state, what_lifts, what_drains, voice_setup | open_threads, project_arc, pending_actions, last_asked_for, anticipated_topics |
| Wake-brief | mood + recommended_opening + voice_setup + anticipated_topics + ... | anticipated_topics + files_to_preload + open_threads + anomalies + suggested_next_action |
| Synthesis output | themes + recurring frustrations/energisers + project arcs + emotional pattern + relational dynamics | themes + recurring patterns + project arcs |
| Longitudinal output | trajectory + identity drift + emotional/relational deltas | trajectory + identity drift |
| Predictive output | mood-matched opening line + anticipated topics | anticipated topics + files-to-preload + suggested next action |

Everything else from v2 is preserved.

---

## At-a-glance: the five modes

| Mode | Cadence | Inputs | Outputs |
|---|---|---|---|
| **Deep Sleep** | Long idle (>4h) or scheduled | Graph + previous-day session | Consolidation, GC, topology, completed-task reflection |
| **REM** | Short idle (15min–4h) | Single seed memory + nearby graph | Generative play, hypothesis, low-priority ASES |
| **Synthesis** | Weekly + on-demand | Week of daily logs + saved comments + new memories | Cross-session insights, theme rooms, contradictions surfaced |
| **Longitudinal** | Monthly + on-demand | Month of compacted summaries + project-arc state | Trajectory analysis, calibration deltas, identity-drift detection |
| **Predictive** | Pre-wake (last 30 min before likely session) | Recent sessions + calendar + open threads | Wake-brief with anticipated topics + files + suggested action |

---

## Ingestion (v3 — same as v2, broader than v1)

Dreaming reads:

1. The Helix graph — typed memories + relationships.json
2. Daily logs — `memory/logs/YYYY-MM-DD.md`
3. Saved comments — `memory/saved/<topic>.md`
4. Voice transcripts — `voice/transcripts/`
5. Compaction summaries — `memory/.compaction/<session-id>/*.md`
6. Session buffer files — staged content compaction promoted but hasn't validated
7. ASES queue + applied/rejected logs
8. Spinal-nerves event/concept memories (faults + patterns) — *new in v2 onwards, retained in v3*
9. Brainstem service health snapshots — *new in v2 onwards, retained*
10. Calendar / task scheduler

The unified read gives dreaming what no single session sees: a longitudinal picture across content + behaviour + infrastructure.

---

## Trigger logic (v3 — same as v2)

### Deep Sleep
- `idle_duration ≥ 4h` AND `last_deep_sleep > 24h ago`, OR
- Scheduled window matches AND idle (the operator's typical 03:00–04:00 quiet)
- Manual: `Athena, dream`
- Auto-trigger: MEMORY.md > 200 lines, ASES queue > 10 pending, contradictions outstanding, spinal-nerves report fault accumulation

### REM
- `idle_duration in [15min, 4h]` AND `last_rem > 30 min ago` AND `rem_count_today < 12`
- Manual: `Athena, wander`

### Synthesis
- Sunday 03:00 local OR every 168 hours since last OR manual `Athena, weekly synthesis`
- Skipped if < 3 days of daily logs

### Longitudinal
- First of month at 03:00 OR every 720 hours since last OR manual `Athena, monthly review`
- Skipped if < 14 days of daily logs

### Predictive
- Idle, within 30 minutes of a typical session-start time (calendar-learned)
- Or when a calendar event suggests the operator will be back soon
- Manual: `Athena, prep for me`

### Suppressed
- User actively typing / skill mid-flight / spinal-nerves health == RED / `no-dream` flag exists / compaction mid-run

---

## Deep Sleep (v3 — phases unchanged from v2)

```
Phase D1–D7  : memory inventory, consolidation, salience decay, file health,
               vector index refresh, ASES processing, archive cleanup
Phase D8     : cluster topology refresh (HDBSCAN); propose room emergences/splits/merges
Phase D9     : write deep-sleep summary
Phase D10    : append wake-hint to today's daily log
Phase R1     : completed-task reflection — typed Helix memories, episodic edges,
               cerebellum skill-promotion candidates
Phase R2     : last-session reflection — calibration signals, wake-brief base
```

Phase R1 (v3 — same as v2 minus mood):
- Compacted-content review (staging memories survive or get deleted)
- Cross-session contradiction sweep
- Skill calibration — did skill outputs survive use?

Phase R2 (v3 — same as v2 minus mood):
- Open-thread extraction — anything in flight or marked "next steps"
- (REMOVED) Mood arc analysis

The mood arc never drove behavior in measurable ways. Cut.

---

## REM (v3 — same as v2)

REM is unchanged. Smart seed selection, hypothesis quality scoring, surprise threshold calibration.

---

## Synthesis (v3 — slightly slimmed from v2)

Weekly. Reads 7+ daily logs + week's saved comments + week's compaction summaries + recent memories. Produces:

### Theme detection (kept)
What did the operator keep coming back to this week? Cluster topic_labels from compaction summaries; emerge themes that cross 3+ sessions.

For each theme:
- Summary memory under `memory/concepts/<theme>.md` (new) or update existing
- Episodic edges to all sessions that touched it
- Delta note: how did this theme change? what was unblocked, what got harder?

### Recurring pattern detection (kept, simplified)
Patterns that show up in 3+ sessions get surfaced as `feedback` memories with `**Why:**` from source events. v2 split these into "frustrations" and "energisers" — v3 just calls them "recurring patterns" without the emotional framing. The action is the same: log the pattern + reasoning + how to apply.

### Project arc deltas (kept)
For each active project (per `memory/projects/<name>.md`):
- Where was it at week start vs end?
- Did it advance, stall, or pivot?
- New blockers? Resolved blockers?
- Update the project memory's status section + add an `event` memory marking the transition.

### Contradiction sweep (kept)
Memories that look contradictory across sessions. Score by recency + confidence; surface the loser as superseded or surface both to the operator for an ASES decision.

### Output
- `dreams/synthesis-<weekly>-<YYYY-WW>.md` — prose summary
- New / updated memories (concepts, projects, feedback)
- `memory/state-snapshots/<YYYY-WW>.json` — week-end snapshot (function-driven fields only — see schema below)
- ASES proposals for any structural shifts

(REMOVED) emotional/relational state at week end. Not measured, doesn't drive replies.

See `references/synthesis.md`.

---

## Longitudinal (v3 — slightly slimmed from v2)

Monthly. Reads ~30 days of synthesis output + state snapshots + project memories + spinal-nerves event/concept memories. Produces:

### Trajectory analysis (kept)
- What's working — capabilities used more, projects advancing, fewer recurring patterns
- What's decaying — capabilities unused 30+ days, projects stalled, recurring patterns
- What's emerging — new themes, capabilities gaining momentum
- What's been silent — domains that should have come up but haven't (anomaly)

### Calibration delta (kept)
- Synthesis-output rules from week 1 vs week 4. What patterns held? Which proved noise?
- Compaction's promotion-survival numbers: trend
- Skill invocation patterns: which earn their place
- ASES queue: applied vs rejected; typical pattern
- Spinal-nerves fault frequencies: which decreased, which compounding

### Identity drift detection (kept)
- Memories suggesting a value/capability/relationship change with the operator that hasn't been ASES-processed
- Surface to ASES for explicit handling

### Output
- `dreams/longitudinal-<month>-<YYYY-MM>.md` — trajectory narrative
- ASES batch proposals for accumulated drift
- Update `memory/state-snapshots/<month>-summary.md`
- "What to focus on" recommendation list — surfaces in next session's wake-brief

(REMOVED) emotional/relational deltas as separate output category. Trajectory + capability change covers the actionable parts.

See `references/longitudinal.md`.

---

## Predictive (v3 — function-driven, no mood matching)

Runs in the last ~30 min before a likely session start. Reads:
- Last session's open threads
- Last session's `next.md` if present
- Calendar events in next ~3 hours
- Recent themes (the operator will likely circle back)
- Spinal-nerves alert banner if any unresolved CRIT or HIGH

Produces `dreams/wake-brief-<YYYY-MM-DD-HHMM>.md`:

```markdown
# Wake-brief — YYYY-MM-DD HH:MM

## Anticipated topics (priority order)
1. <open thread from last session> — files: <relevant file path>
2. <anticipated topic based on recent work> — files: <relevant output or skill file>
3. <active in-flight work item> — likely the active thread

## Files to pre-load
- atlas/SKILL.md (orientation)
- skills/dreaming/SKILL.md (this skill, in case the operator asks for changes)
- memory/projects/<relevant-project>.md (in case the topic comes up)

## Open threads
- <thread name> — not yet actioned by the operator
- <thread name> — in flight

## Anomalies (from spinal-nerves)
- None CRIT. (List any open MED/HIGH faults here)

## Suggested next action
- The operator will likely continue from where they left off. Be ready for either
  continuation or a new direction. If they ask "where are we?", read from open threads.

## Open questions the operator might ask
- "Did spinal-nerves catch X?" — fault history is in event memories tagged spinal-nerves
- "What's our pattern this week?" — last synthesis output at dreams/synthesis-<YYYY-WNN>.md
- "Is everything booted?" — brainstem.status
```

(REMOVED) "mood" field, "voice_setup" with warmth match, "first_words_should match end-state". The wake-brief is a *function-driven* prep, not a tonal coaching document.

See `references/predictive.md` and `references/wake-brief-schema.md` (v3 update — slimmed).

---

## State snapshots (v3 — function-driven only)

`memory/state-snapshots/current.json` schema (v3):

```json
{
  "as_of": "2026-05-09T03:00:00Z",
  "computed_by": "deep-sleep | synthesis | longitudinal | predictive",

  "open_threads": [
    {"name": "<thread-name>", "age_days": 0, "next_action": "the operator may want to verify this is done"},
    {"name": "<thread-name>", "age_days": 0, "next_action": "Run deploy script"}
  ],

  "active_projects": {
    "<your-core-project>": "in-flight",
    "synapse-locus": "design-complete-build-pending",
    "<your-product-project>": "deployed-iterating"
  },

  "pending": {
    "ases_queue_count": 3,
    "compaction_staging_count": 12,
    "memory_md_lines": 183,
    "memory_md_lines_limit": 200,
    "open_faults_unresolved": 2
  },

  "last_user_signals": {
    "last_user_message_summary": "the operator asked to deploy bundle and gave new evolution requests",
    "last_session_end_at": "2026-05-09T07:25:00Z",
    "last_session_action_state": "in-flight"
  },

  "anticipated_topics_next": [
    {"topic": "<likely-topic>", "confidence": 0.8},
    {"topic": "<secondary-topic>", "confidence": 0.5}
  ],

  "skill_health_summary": {
    "all_loadable": true,
    "errored_in_24h": [],
    "unused_60d": ["migration"]
  },

  "last_dream_modes": {
    "deep_sleep": "2026-05-09T03:00:00Z",
    "rem": "2026-05-08T18:42:00Z",
    "synthesis": "2026-05-04T03:00:00Z",
    "longitudinal": "2026-05-01T03:00:00Z",
    "predictive": "2026-05-09T13:30:00Z"
  }
}
```

Compare to v2: gone are `operator.mood`, `operator.energy`, `operator.focus_pattern`, `trust_state`, `what_lifts`, `what_drains`, `recent_strengtheners`, `recent_erosions`. What remains is **what's pending, what's open, what's likely next** — the prep, not the projection of feelings.

See `references/state-snapshots.md` (v3 schema).

---

## Wake-brief (v3 schema — function-driven)

```json
{
  "schema_version": "3",
  "produced_by": "predictive | deep-sleep | manual",
  "produced_at": "2026-05-09T14:00:00Z",
  "for_session_starting": "2026-05-09T14:30:00Z (estimated)",
  "freshness_hours": 0.5,

  "anticipated_topics": [
    {"topic": "...", "confidence": 0.8, "files": ["..."], "open_question": null}
  ],

  "files_to_preload": ["atlas/SKILL.md", "..."],

  "open_threads": [
    {"thread": "...", "age_days": 0, "next_action": "..."}
  ],

  "anomalies": [
    {"source": "spinal-nerves", "fault_id": "...", "severity": "MED", "summary": "..."}
  ],

  "suggested_next_action": "...",

  "open_questions_operator_might_ask": [
    {"question": "...", "where_to_look": "..."}
  ]
}
```

(REMOVED) `mood`, `voice_setup`, `do_not_lead_with`, `recommended_opening`. The opening is whatever feels natural in the moment; v3 doesn't pre-script it.

See `references/wake-brief-schema.md` (v3).

---

## Reflection — Helix integration (v3 — same as v2)

Six-mode reflection structure preserved:

| Mode | Reflects on | Fires in | Output |
|---|---|---|---|
| Active task | In-flight work | REM (~30%) | Tactical hints |
| Completed task | Just-finished work | Deep Sleep R1 | Helix memories, edges, cerebellum candidates |
| Last session | Previous session's full daily log | Deep Sleep R2 | Calibration signals + wake-brief base |
| Week | Week of daily logs | Synthesis | Theme memories, pattern feedback, ASES batch |
| Month | Month of synthesis outputs | Longitudinal | Trajectory memories, calibration delta, identity-drift signals |
| Pre-session | Last session + calendar | Predictive | Wake-brief |

What dreams produce — Helix tier mapping:

| Output | Helix tier | Where |
|---|---|---|
| Tactical hints | Tactical | Read by next session bootstrap |
| Wake-brief | Tactical | `dreams/wake-brief-*.json` + `.md` |
| New typed memories | Semantic | Helix files |
| Relationship updates | Episodic | `relationships.json` |
| MEMORY.md hook rewrites | Semantic (the index) | Always-loaded |
| State snapshots | Tactical-meta | `memory/state-snapshots/` (function-driven only) |
| Theme memories | Semantic | Helix `concept` type |
| ASES proposals | Gated | `/ASES.md` queue |
| Cerebellum skill candidates | Gated | `cerebellum-v300/references/skill-promotion.md` |

Calibration signals (Helix `SELF-IMPROVEMENT-LOOP.md`):
- Explicit corrections → `feedback` memory
- Implicit validations → existing feedback updated
- Memory gaps (re-explanations) → rewrite weak hooks
- Stale-memory contradictions → `CONTRADICTS` edge → next dreaming cycle resolves

Full procedure: `references/reflection.md`.

---

## Failure modes (v3 — same as v2)

| Failure | Detection | Recovery |
|---|---|---|
| Mid-dream user input | gateway interrupt | Save partial state to `dreams/.partial-{type}-{ts}.json`; abort; resume |
| Daemon crash | spinal-nerves heartbeat miss | Restart on next eligible window |
| Local model unavailable | retry with backoff | Heuristic-only synthesis (poorer output, flagged) |
| Disk full when writing dream products | hippocampus reports | Defer + retry; spinal-nerves alerts |
| State snapshot JSON corruption | parse fail | Restore from previous; mark "DEGRADED" in wake-brief |
| Wake-brief older than 36h | bootstrap freshness check | Plain bootstrap fallback |
| Dream produces consistently rejected ASES | rejection rate > 0.7 over 2 weeks | Adjust seed-selection weights; fall back if no improvement |
| Two cycles running simultaneously | mutex check | Reject second; log incident |

All failures route a heartbeat to spinal-nerves.

---

## the operator-facing affordances

| Phrase | Effect |
|---|---|
| `Athena, dream` | Run a Deep Sleep cycle now |
| `Athena, wander` | Single REM cycle |
| `Athena, weekly synthesis` | Run synthesis ad-hoc |
| `Athena, monthly review` | Run longitudinal ad-hoc |
| `Athena, prep for me` | Run a predictive cycle (write wake-brief now) |
| `Athena, what did you dream?` | Show recent dream products + state snapshot |
| `Athena, stop dreaming` | Set `no-dream` flag for 24h |
| `Athena, what's my pattern this week?` | Output latest synthesis summary |
| `Athena, what's the trajectory?` | Output latest longitudinal summary |
| `Athena, what's pending?` | Show current state snapshot's `open_threads` + `pending` |

(REMOVED) `Athena, what's your read on me right now?` — that was mood-tracking framing. v3 has nothing to read other than facts already in MEMORY.md.

---

## Cost / benefit (v3)

- **Idle CPU during dreams**: ~5-25% sustained for 5-30 min (Deep Sleep), <5% (REM), ~10-15% (Synthesis 15-45 min), 20-40% (Longitudinal 30-60 min monthly)
- **Storage**: ~30-50 MB/year of dream products + state snapshots
- **Wake-brief value**: target ≥ 70% of anticipated topics actually come up in the session
- **Synthesis value**: target ≥ 1 actionable insight per weekly cycle
- **Failure budget**: 3+ skipped cycles in a row → spinal-nerves alerts

---

## What v3 dreaming does NOT do

- Does NOT modify SOUL/IDENTITY/USER directly. ASES-gated.
- Does NOT auto-apply ASES proposals it generates.
- Does NOT export user data to external services.
- Does NOT consume user-facing tokens (local model when possible).
- Does NOT run during active sessions.
- Does NOT silently fail.
- **(NEW) Does NOT track mood, energy, trust state, emotional shifts, or relational dynamics.** That layer was theatrical in v2; cut in v3. If we re-add it later, it'll be as **measured preferences** (terse-after-midnight, hates-progress-percentages) that demonstrably change replies — not as a feeling label that gets ignored.

---

## References (v3)

- `references/deep-sleep.md` — phases D1–D10 + R1–R2 (v3 — mood arc removed)
- `references/rem-cycle.md` — REM procedure
- `references/synthesis.md` — weekly cross-session synthesis (v3 — emotional pattern removed)
- `references/longitudinal.md` — monthly trajectory (v3 — relational dynamics removed)
- `references/predictive.md` — pre-wake prep (v3 — function-driven only)
- `references/reflection.md` — six-mode reflection
- `references/wake-brief-schema.md` — wake-brief v3 schema (slimmed)
- `references/state-snapshots.md` — schema + lifecycle (v3 — function-driven fields only)
- `references/dream-products.md` — output schemas (v3)
- `references/triggers.md` — idle detection + trigger logic
- `references/integration.md` — how dreaming hooks the rest

External pointers:
- `/skills/thalamus-v200/references/dream-protocol.md` — original consolidation phases
- `/skills/cerebellum-v300/references/coordination-layer.md` — coordination during idle
- `/skills/cerebellum-v300/references/skill-promotion.md` — receives candidates from R1
- `/skills/helix-memory/SKILL.md` — three-tier architecture
- `/skills/helix-memory/MEMORY-TYPES-AND-STRUCTURE.md` — frontmatter schema
- `/skills/helix-memory/GRAPH-AND-RELATIONSHIPS.md` — episodic edge types
- `/skills/helix-memory/SELF-IMPROVEMENT-LOOP.md` — the loop reflection drives
- `/skills/compaction/SKILL.md` — sister active-session skill (v2)
- `/skills/hippocampus/SKILL.md` — write-path discipline
- `/skills/spinal-nerves/SKILL.md` — fault detection + repair (v2)
- `/skills/brainstem/SKILL.md` — service catalogue (read for context)
- `/ASES.md` — proposal queue
- `/MEMORY.md` — index that gets updated

---

*A system that never dreams becomes brittle. v3 dreams the way we can actually verify: cycles that produce structured outputs that demonstrably change next-session behaviour. No theatre, no faked feelings — just synthesis, prediction, prep.*
