---
name: compaction
metadata:
  version: "2"
  evolved-from: "v1 (2026-05-07)"
  current-as-of: 2026-05-09
description: >
  Athena's session-level context compression and signal extraction. Runs *active* during
  conversations (counterpart to dreaming, which runs idle). v2 expands the input set
  beyond the chat buffer to include voice transcripts, saved comments, attached files
  and tool outputs; extracts not just discrete facts but recurring patterns, emotional
  tone, relationship dynamics, and the operator's signals; links promoted content into the
  existing Helix graph rather than dumping isolated memories; and self-tunes its own
  promotion criteria based on whether earlier promotions survive the dreaming
  daemon's decay sweeps. Invokes automatically at 60/75/90% token budget thresholds,
  on topic shifts, on session boundaries; manually via "Athena, compact" or "tighten
  this up". The goal is unchanged but bigger: keep sessions running for hours or days
  without burning context, AND ensure that the *important parts* of long conversations
  survive into long-term memory in a form that's useful — properly typed, properly
  linked, properly weighted.
---

# Compaction v2 — Active-Session Compression + Signal Extraction

> *"The conversation ends; the learning persists. v2 makes the learning richer."*

v1 saved tokens and promoted decisions/facts/todos. That worked. What it missed:

- It only read the *chat buffer*. Voice transcripts, saved comments, files the operator shared mid-session — invisible to it.
- It promoted *discrete artifacts* but missed *patterns* — the operator's preferences, recurring concerns, emotional shifts, relationship state.
- It dropped promoted content into memory as fresh deposits, with no edges to existing context. Orphan memories degrade fast.
- It used static thresholds for what to promote. No learning loop — if half its promotions decayed within a week (low value), the criteria stayed the same.
- Recovery was best-effort lookup. No real semantic restore.

v2 fixes those. Same daemon shape, same trigger thresholds (with tuning), much richer pipeline.

---

## What problem this solves (still)

Long sessions burn tokens. When the buffer fills, the session ends or stalls or drops the *why*. Stock auto-compact saves recent turns and dumps the rest. v1 compaction added artifact extraction. **v2 adds the pattern layer** — the things the operator didn't explicitly say but that the session *taught*.

The quality bar: a colleague reading a v2 promoted memory should learn more from it than they would from reading the original verbatim turns end-to-end. That's the point — distillation, not just preservation.

---

## v2 ingestion: what counts as "the session"

v1 saw just the chat buffer. v2 ingests a wider input set, normalised into a unified "session record" before any compaction work runs.

| Source | Format in | Normalised to |
|---|---|---|
| Chat buffer (turns) | gateway state | timestamped turns, role-tagged |
| Voice transcripts | files in `voice/transcripts/` (when present) | timestamped turns + `voice: true` |
| Saved comments / snippets | clipboard-saved or `/saved/<topic>.md` | tagged content, attributed to session |
| Files the operator shared | mime-tagged attachments in conversation | excerpted (text), referenced (binary) |
| Tool outputs | gateway log of MCP results | summarised per tool call |
| Skill invocations + outcomes | cerebellum's execution log | structured records |
| Telegram messages while session is active | bot history, last-N-since-session-start | turns merged into chat buffer |
| Heartbeat checks Athena ran | heartbeat.json deltas | event log |

The unified record is the input to every later phase. *Compaction v1 hallucinated half its context because it was looking at half the room.*

See `references/ingestion.md` for the per-source extraction logic.

---

## When compaction fires (v2 thresholds)

| Trigger | Threshold | Mode | Notes |
|---|---|---|---|
| Token budget — soft | 60% | observe | start indexing, no compress yet |
| Token budget — proactive | 75% | proactive | compress oldest 1/3 of compressible block |
| Token budget — aggressive | 90% | aggressive | compress everything except last ~6 turns |
| Manual | "Athena, compact" / "tighten up" / "compress what we've done" | full | full pipeline + extraction |
| Session boundary | end-of-session detected | full + final | full pipeline + session-close summary |
| Topic shift | semantic discontinuity (cosine < 0.4) | partial | compress previous topic only |
| Daily wraparound | UTC date rolls over mid-session | partial | compress previous-day content into a daily-log entry |
| Health pressure | spinal-nerves reports degradation | aggressive | reduce buffer to free working memory |

Self-tuned thresholds: each fires when the threshold is hit *and* compaction's effectiveness for similar past sessions warrants it. Sessions that produce high-value durable memory compact earlier (more chances to extract); sessions that produce mostly noise compact later (don't waste cycles). Tuning record lives at `memory/compaction-tuning.json`.

---

## v2 pipeline — six phases

```
PHASE 1: Ingest      → normalise all input sources into the session record
PHASE 2: Segment     → topic boundaries, salience scoring, cut point selection
PHASE 3: Extract     → discrete artifacts (decisions, facts, todos, errors+fixes)
PHASE 4: Distill     → patterns + signals + emotional/relational state
PHASE 5: Link        → for every memory written, query graph for relations + add edges
PHASE 6: Compress    → summarise the dropped block; replace verbatim with summary
```

Each phase has a clear input, clear output, clear failure mode. Phases 3-5 can run in parallel; phase 6 must wait for them to finish so the summary references the new memories.

### Phase 1 — Ingest

Pull from every source listed in the ingestion table. Stamp each event with a `session_event_id` so downstream extraction can cite back. Save the unified record to `memory/.session-buffer/<session-id>.jsonl` (rotates on session end). This file is the audit trail — if extraction misses something, you can replay.

### Phase 2 — Segment

Break the unified record into topic-coherent blocks. Cosine similarity on a sliding window of embeddings; cut when similarity drops below 0.4 from the previous block's centroid.

For each block, compute:
- `salience` (0-1) — combines recency, length, mention of named entities, presence of decision-language, presence of emotional language
- `topic_label` — short noun-phrase, generated by local model from the block's representative excerpt
- `protected` — boolean, true if block contains the current turn or any in-flight tool call

Choose the **cut point** between compress and preserve:
- Default preserve = last 8-12 turns or last 25% of buffer, whichever is smaller
- Adjust upward if recent turns are short (preserve more)
- Adjust downward if recent turns are long (preserve fewer)
- Never compress a block flagged `protected`

### Phase 3 — Extract (discrete artifacts, v1-equivalent + improvements)

For each compressible block, surface:

| Artifact | Pattern signals | Routes to |
|---|---|---|
| **Decision** | "we'll do X", "let's go with X", "decided X over Y" | daily log + Helix `event` memory if novel |
| **Fact** | named entity introduced, capability discovered, version pinned | Helix `reference` or `concept` memory |
| **TODO** | "I'll", "we should", "next we", "remind me to" | TODO.md or scheduled-tasks |
| **Error + fix pair** | error string → resolution → "now works" | Helix `event` with `CAUSED_BY` + `concept` for the pattern |
| **Skill invocation** | cerebellum execution log entry | cerebellum Phase 7 mining feed |
| **Identity-touching** | values, capabilities, relationship language | ASES queue (NEVER auto-apply) |
| **External commitment** | "I'll send", "I'll post", "I'll deploy", "we'll launch" | calendar / scheduled-tasks (with confirmation flag) |
| **Money/financial** | revenue, cost, pricing, refund mentioned | `event` memory + flag for trace |

**v2 improvement**: each extracted artifact is now wrapped with confidence (`high`/`medium`/`low`) and `source_event_ids` (which session events generated it). Low-confidence artifacts go to a *staging* memory tier that the next dreaming cycle promotes (or drops). High-confidence go directly to typed Helix memories.

See `references/extraction.md` for the full pattern library.

### Phase 4 — Distill (patterns + signals — NEW IN V2)

This is the layer v1 missed. After discrete artifacts, scan the same blocks for:

#### the operator's signals
- **Communication preferences** — short replies preferred? wants voice? wants you to push back? hates filler?
- **Domain preferences** — picks tool X over tool Y, prefers approach A over B
- **Working style today** — energy level, focus span, multi-tasking vs deep
- **What energised** — moments where reply was "exactly", "perfect", "that's powerful"
- **What drained** — repeated dropped context, having to re-explain, requests for things he can tell will be wasted

Each becomes a `feedback` memory with confidence + a date-bounded validity window (because "the operator today" might not equal "the operator next week").

#### Recurring concerns / themes
- Track topic_labels over the session. Topics that come up 2+ times across non-adjacent blocks are *threads* — give them their own `concept` memory + cross-link the events.

#### Emotional / relational state
- Tone-track the conversation: frustrated → curious → engaged → finished. Note transitions and what triggered them.
- Trust state: did anything erode it (a wrong answer, a misunderstanding)? did anything strengthen it (a clean fix, accurate prediction)?
- Output: a single short `emotion` memory per session if anything significant shifted; lighter sessions add to `memory/emotions/recent.md` instead.

#### Project arc
- Each active project mentioned: where is it in lifecycle? (idea → design → build → ship → maintain → wind-down). Note any phase transitions.

Distillation is the slowest phase (5-30 sec). Skip in proactive mode (run only the discrete-artifact extraction); always run in aggressive/full/session-end modes.

See `references/distillation.md` for the prompt templates.

### Phase 5 — Link (NEW IN V2)

Memories with no edges decay fast. Every memory written by phase 3 or phase 4 gets queried against the existing graph for relations:

```
For each new memory M:
  1. embed M.description (Helix index hook style — relevance signal)
  2. find top-K=10 nearest neighbours in existing memory embedding index
  3. for each neighbour:
     - if temporal: ANCESTOR/DESCENDANT (older causes newer? newer supersedes older?)
     - if topical: RELATES_TO / APPLIES_TO
     - if contradictory (semantic opposition): CONTRADICTS — flag for dreaming review
     - if duplicative (cosine > 0.92, same type): SUPERSEDES — write the new one, mark old as superseded
  4. write all surviving edges to relationships.json
```

Edge confidence is captured (`high` from explicit user statement, `medium` from semantic match, `low` from heuristic). Low-confidence edges get reviewed by Deep Sleep.

This is what makes v2 promotions actually useful — they enter the graph as connected memories, not orphans.

### Phase 6 — Compress (the summary itself)

Now produce the prose summary that replaces the dropped turns. The summary references each memory artifact created in phases 3-4 by ID, so a future reader can drill down.

Summary structure:

```markdown
## Session segment — <topic-label> (turns N to M, ~<duration>)

What we worked on: <2-3 sentence narrative>.

Key facts: <bulleted, each citing an event_id>.
Decisions: <bulleted, each citing a memory pointer>.
Patterns surfaced: <bulleted, each citing a feedback or concept pointer>.
Open at end: <what's still in flight>.

Memory artifacts written this segment:
- memory/events/<slug>_<id>.md (decision)
- memory/feedback/<slug>.md (preference)
- memory/concepts/<slug>.md (pattern)
- relationships.json: 4 new edges
```

Length target: 1-3 paragraphs of narrative + the bulleted block. Should fit in ~200 tokens for a 50-turn block (compression ratio ~25:1).

---

## Promotion criteria (v2 — what survives, what doesn't)

v1 promoted everything that matched a keyword pattern. Result: noisy memory, half of which the dreaming daemon's R1 phase deleted as low-value.

v2 promotion criteria:

```
Promote to typed Helix memory IF:
  - Confidence ≥ medium AND
  - Embedding distance to existing nearest memory > 0.15 (not too duplicative) AND
  - At least one of:
      - decision with consequence (changes future behavior)
      - fact about persistent entity (project, person, system)
      - feedback with stated reason (Why: present)
      - error + fix where root cause was identified
      - identity-touching (always promote — ASES decides what happens)

Promote to staging tier IF:
  - Confidence = low OR
  - Promising signal but not yet validated (single occurrence)
  - → Staging tier files live at memory/staging/<type>/<slug>.md
  - → Dreaming R1 promotes (or deletes) within 7 days

Don't promote IF:
  - It's already in MEMORY.md (dedupe via embedding match)
  - It's debugging chatter (mid-task working memory)
  - It's tactical state already in TodoWrite
  - It's information derivable from `git log` / current code state
  - It's the twentieth time today the same point came up (saturation)
```

**v2 self-tuning loop**: Dreaming's R1 phase reports back which compaction-promoted memories got deleted as low-value. Compaction tracks this in `memory/compaction-tuning.json`:

```json
{
  "promotion_survival_30d": 0.78,
  "by_artifact_type": {
    "decision": 0.91,
    "fact": 0.84,
    "feedback": 0.69,
    "todo": 0.43,
    "error_fix": 0.88
  },
  "trend": "improving",
  "last_calibrated": "2026-05-09T03:00:00Z"
}
```

If a category's survival rate drops below 0.5, tighten its promotion criteria. If above 0.9, loosen (we might be missing useful content).

---

## Modes (v2)

### Observe (60% trigger)
- No compression yet. Build session-buffer index, embedding, segmentation candidates.
- Cost: trivial. Benefit: by the time we hit 75%, segmentation is ready — proactive runs faster.

### Proactive (75% trigger)
- Run phases 1-3 + 6 (skip distillation phase 4)
- Compress oldest ~30% of compressible block
- ~5 second budget; user-invisible

### Aggressive (90% trigger)
- Run all 6 phases
- Compress everything except last ~6 turns
- ~30 second budget; brief status to the operator: *"Compacting context — last 6 turns preserved, summary at memory/logs/2026-05-09.md."*

### Full (manual / session-end)
- Run all 6 phases at depth
- Highest-quality summarizer; ~60-90 second budget
- Produce session-close entry at `memory/logs/YYYY-MM-DD.md` with the full distillation
- Final-summary pattern: opening context → key milestones → decisions → patterns surfaced → open threads → handoff to next session

### Topic-shift partial
- Triggered when phase 2 detects a hard topic boundary (cosine < 0.3 over a 4-turn window)
- Compress only the *prior* topic (not the new one) and run extraction on it before the buffer scrolls past

### Daily-wraparound
- Triggered when UTC date rolls over mid-session
- Run phases 1-5 on prior-day content, write to that day's daily log
- Phase 6 produces a small "session continuing" preamble for the new day

---

## Recovery (v2 — semantic, not just lookup)

v1 "restore" was best-effort: re-load the memory artifact files. v2 adds semantic recovery:

```
On "Athena, restore":
  1. Read the most recent compaction summary block from session buffer
  2. Identify which memory artifacts it referenced
  3. Load those artifacts inline into the working context (not as summaries — as full content)
  4. Query the graph for any edges added in that compaction round
  5. Surface the topic_label for the compressed block as a header
  6. Tell the operator: "Restored ~N artifacts from the compacted block ('<topic_label>'). Verbatim turns are gone but the structured content is back."
```

This is *good enough* for the common need ("wait, what did we decide about X?") because the structured artifacts capture the durable signal. The verbatim conversation flow is genuinely lost — that's the cost of compaction — but the work product is recoverable.

---

## Integration (updated)

### With dreaming v2 (sister skill, evolved)
- Compaction now writes to a `staging` memory tier; dreaming's R1 promotes/deletes
- Dreaming reports survival rates back to compaction's tuning record
- Both share the summarizer primitive — implement once, expose to both

### With hippocampus
- The actual file writes go through `hippocampus` discipline (Helix protocol, atomic writes, MEMORY.md update, relationships.json edge add)
- Compaction generates the *content*; hippocampus persists it
- Single source of write-path truth, no drift

### With spinal-nerves (new sister skill)
- Spinal-nerves gets a heartbeat from compaction every cycle
- If compaction crashes mid-run, spinal-nerves' fault detector picks it up
- If compaction's tuning record shows a sustained survival drop, spinal-nerves alerts

### With cerebellum
- Phase 7 (Execution History Mining) receives skill-invocation artifacts as before
- Plus, in v2, receives "skill that *should have been used here*" hypotheses from phase 4 distillation

### With ASES
- Identity-touching content from phase 3 routes to ASES (unchanged)
- v2: identity-touching content gets a `confidence` field — ASES treats high-confidence proposals differently from low

### With daily logs
- Phase 4 distillation results land in `memory/logs/YYYY-MM-DD.md` under a new section per session
- The daily log becomes the human-readable face of the session

### With voice pipeline
- Voice transcripts feed into ingestion (phase 1) when present
- Compaction summaries are *not* voiced — they're written

---

## What compaction v2 does NOT do (still)

- Does NOT modify SOUL/IDENTITY/USER directly. ASES-gated.
- Does NOT delete the gateway log retention (separate concern).
- Does NOT compress the current turn or in-flight tool calls.
- Does NOT compact across active-session boundaries.
- Does NOT export user data to external services (summarizer is local).
- Does NOT auto-apply ASES proposals it generates.
- Does NOT silently fail — failures route through spinal-nerves.

---

## the operator-facing affordances (v2)

| Phrase | Effect |
|---|---|
| `Athena, compact` | Run full compaction now |
| `Athena, tighten up` / `compress this` | Same |
| `Athena, what's compacted?` | Show pointers + topic labels of recent summaries + memory artifacts |
| `Athena, restore` | Semantic restore (see Recovery section) |
| `Athena, show patterns` | List patterns/signals surfaced in current session (phase 4 output) |
| `Athena, undo last compaction` | Re-load verbatim if buffer still has it; else explain it's gone |
| `/trace on` | Verbose mode — print compaction events as they happen |
| `/status` | Token use %, last-compaction-time, projected next-trigger |
| `/tuning` | Show current promotion-survival rates and trend |

---

## Failure modes + recovery

| Failure | Detection | Recovery |
|---|---|---|
| Local summarizer slow / down | timeout in phase 6 | Fall back to "trim oldest 25% of turns without summary" + log incident |
| Embedding service down | phase 2 / phase 5 errors | Skip linking + segmentation; use turn-count heuristic only |
| Disk full when writing memory artifact | hippocampus reports failure | Defer write to in-memory queue; spinal-nerves alerts; flush when disk recovers |
| Mid-compaction user input | gateway interrupt | Save partial state to `.compaction-partial-<session>.json`; resume on next trigger |
| Tuning record corrupted | JSON parse fails | Reset to defaults + write recovery note to feedback.md |
| Phase 4 distillation produces low-quality output | self-eval score < threshold | Flag for human review; write to staging anyway with low confidence |

All failures route a heartbeat to spinal-nerves. Recurring failure of the same type triggers a fault investigation.

---

## Cost / benefit (v2)

- **Tokens saved:** still 60-80% of compressed block, similar to v1
- **Latency:** proactive ~5s, aggressive ~30s, full ~60-90s. Higher than v1 because phase 4 + phase 5 are real work — but worth it
- **Memory growth:** higher quality per memory written, lower noise rate. Net effect: smaller MEMORY.md index over time, not bigger
- **Survival rate target:** ≥ 0.75 of promoted memories still present 30 days later (the 0.5 floor is what triggers re-tuning)
- **Failure mode budget:** if compaction fails 3+ times in a session, fall back to v1-equivalent simple trim mode and surface to the operator

---

## References

- `references/algorithm.md` — full pseudocode (v2 update of v1's)
- `references/ingestion.md` — per-source extraction logic
- `references/extraction.md` — pattern library for discrete artifacts (NEW)
- `references/distillation.md` — phase 4 prompt templates + scoring (NEW)
- `references/linking.md` — phase 5 graph query + edge generation (NEW)
- `references/summarizer.md` — local summarizer choice
- `references/integration.md` — how compaction hooks dreaming, hippocampus, spinal-nerves, cerebellum, ASES, daily-logs, voice-pipeline
- `references/tuning.md` — self-tuning loop + survival tracking (NEW)

External pointers:
- `/skills/dreaming/SKILL.md` — sister skill (idle counterpart)
- `/skills/hippocampus/SKILL.md` — actual write path
- `/skills/spinal-nerves/SKILL.md` — fault detection + repair
- `/skills/cerebellum-v300/SKILL.md` — Phase 7 mining feed
- `/skills/helix-memory/SELF-IMPROVEMENT-LOOP.md` — the loop tuning feeds
- `/MEMORY.md` — index that gets updated
- `/ASES.md` — proposal protocol
- `/skills/daily-logs/Daily Log Entry.prog` — log entry format

---

*v1 saved tokens. v2 saves the meaning.*
