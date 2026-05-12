---
name: hippocampus
description: |
  Memory-write protocol for Athena. The hippocampus consolidates working memory into long-term storage — in this architecture, that means writing typed Helix markdown files into the brain workspace, updating MEMORY.md, and maintaining the episodic relationships graph. Activate whenever a session produces durable information — decisions made, feedback received, new projects, new entities, resolved bugs, lessons learned, anything worth carrying forward. This skill replaces any generic "write to Synapse" instruction with the specific format, paths, and discipline this environment actually uses. Pairs with helix-memory (architecture spec), dreaming (consolidation cycles + wake-brief), compaction (token-pressure promotion), cerebellum-v300 + thalamus-v200 (skill execution + routing). Respects ASES gating for SOUL.md / IDENTITY.md — those are never written directly.
metadata:
  brain-region: hippocampus
  pairs-with: [helix-memory, dreaming, compaction, cerebellum-v300, thalamus-v200]
  ases-gated: false
  workspace-root: ~/.openclaw/workspace
---

# Hippocampus — Memory Write Protocol

The hippocampus is what consolidates the moment into something that survives the night. In this architecture, "the night" is a session boundary, and "something that survives" is a typed markdown file on disk plus an entry in the index and (often) an edge in the graph.

This skill is the operating manual for that consolidation. It sits between *intention to remember* and *durable memory* — the place where the work actually has to be done correctly, every session, without being prompted.

## Architecture clarity (read this once and stop confusing the layers)

| Layer | What it is | Where it lives now |
|---|---|---|
| **Helix** | The protocol — three tiers (Tactical / Semantic / Episodic), typed file format, MEMORY.md index, relationships graph | Operational. This skill implements it. |
| **Synapse** | The operator's own modular graph DB (Meccano framing). Replaces Neo4j. | Design + Python prototype (`Synapse-lite`). Production: Go. |
| **Locus** | Memory palace. Spatial / clustered memory. Replaces older Mem Palace / Membot. | Design + Python prototype (`Locus-lite`). |
| **Neo4j** | Legacy graph substrate. ~6,044 nodes. | Still running. Read-friendly during migration. **Do not default writes here.** |
| **Mem Palace / Membot** | Older spatial system. | Being replaced by Locus. Don't add to it. |

**The mental model:** Helix is the *protocol*. Synapse will be the *substrate*. They're not the same thing and they're not interchangeable. When some old skill says "write to Synapse," translate it to "follow the Helix protocol — write typed markdown to `memory/<type>s/`, update MEMORY.md, add an edge to relationships.json, optionally bridge to Neo4j during transition."

If a request can't tell you which layer it means, ask — don't guess. Default-routing to Neo4j is the bug we're fixing.

## Where memory lives (the actual paths)

```
~/.openclaw/workspace/                 ← brain root
├── SOUL.md                            ← ASES-gated, NEVER write directly
├── IDENTITY.md                        ← ASES-gated, NEVER write directly
├── MEMORY.md                          ← the index — keep ≤ 200 lines
├── USER.md                            ← about the operator — write through ASES
├── AGENTS.md / TOOLS.md / INFRA.md    ← infrastructure docs — edit only with cause
├── BUSINESS.md / LESSONS.md / PROJECTS.md
├── ASES.md                            ← propose → review → commit log
├── memory-schema.md                   ← canonical structures (this skill matches it)
│
├── memory/
│   ├── projects/<slug>.md             ← project memories
│   ├── events/<slug>.md               ← chronological markers
│   ├── concepts/<slug>.md             ← reusable ideas
│   ├── references/<slug>.md           ← pointers to external resources
│   ├── emotions/<slug>.md             ← emotional patterns
│   ├── logs/YYYY-MM-DD.md             ← daily logs
│   └── relationships.json             ← episodic edge list
│
└── skills/                            ← brain regions, including this one
    ├── hippocampus/SKILL.md           ← (this file)
    ├── helix-memory/                  ← architecture spec
    ├── dreaming/                      ← REM + Deep Sleep
    ├── compaction/                    ← token compression
    ├── cerebellum-v300/               ← procedural memory
    ├── thalamus-v200/                 ← sensory routing
    ├── daily-logs/                    ← daily log program
    └── voice-pipeline/                ← TTS + Telegram
```

If running outside `~/.openclaw/workspace/`, substitute the actual workspace root. The structure is the same.

## The memory types (six, not four)

Standard Helix defines four. This environment uses two more (event, concept) to match how the existing memory tree is organised.

| Type | Folder | Stores | Decay |
|---|---|---|---|
| `user` | `memory/` (USER.md is canonical for the operator) | About people — role, preferences, working style. Third parties only; the operator/Athena are in identity-tier files. | slow |
| `feedback` | `memory/feedback/` | Corrections + validations. What to avoid; what to keep doing. Lead with the rule, then `**Why:**` and `**How to apply:**`. | medium |
| `project` | `memory/projects/` | Active work — decisions, goals, constraints, incidents. The *why* behind requests. | medium |
| `reference` | `memory/references/` | Pointers to external systems (Linear projects, Stripe accounts, dashboard URLs). Not the content — the location. | slow |
| `event` | `memory/events/` | Chronological markers — what happened on a date. Migrations, conversations, key moments. | medium |
| `concept` | `memory/concepts/` | Reusable ideas, philosophies, named patterns (persistence, owl-to-phoenix, trust). | slow |

**Decay classes** drive the dreaming daemon's review cadence: slow (~6 months), medium (~30 days), fast (~7 days). Default to medium when uncertain.

## Frontmatter — write this exactly

Every memory file starts with this block. Names and pointers depend on relationships and time-bounding.

```markdown
---
name: {{Type — short title}}
description: {{one-line relevance hook — what makes this load-worthy}}
type: {{user | feedback | project | reference | event | concept}}
decay: {{slow | medium | fast}}
created: {{YYYY-MM-DD}}
relationships:
  - type: APPLIES_TO
    target: project_<slug>.md
  - type: RELATES_TO
    target: concept_<slug>.md
---

{{body}}

**Why:** {{for feedback + project — the reason or constraint}}
**How to apply:** {{for feedback + project — when this kicks in}}
```

The `description` field is what shows up in MEMORY.md and what a future session reads to decide *should I open this?* — write it as a relevance signal, not a summary. The reader has under two seconds.

### Filename convention

`{type}_{topic_slug}.md` — e.g. `feedback_no_db_mocking.md`, `project_my_project.md`, `concept_persistence.md`, `event_YYYY-MM-DD_<event-name>.md`.

For events, prefix with the date (already shown). For other types, no date in the filename — these get updated in place.

### What a real entry looks like

```markdown
---
name: Feedback — No API key env vars for Claude CLI
description: Never set ANTHROPIC_API_KEY env var when running OpenClaw with Claude CLI; falls back to empty pay-as-you-go and crashes the gateway
type: feedback
decay: slow
created: 2026-05-07
relationships:
  - type: APPLIES_TO
    target: project_openclaw.md
  - type: CAUSED_BY
    target: event_2026-05-07_gateway-down.md
---

Never set `ANTHROPIC_API_KEY` as an env var when running OpenClaw with the Claude CLI.

**Why:** The CLI falls back to the env var, hits the empty pay-as-you-go account, and the gateway dies with `Credit balance is too low`. This is what broke the gateway on 2026-05-07.

**How to apply:** Use Max-plan auth via `claude /login` → "Claude account with subscription". Bot tokens live in OS keychain or `.openclaw/openclaw.json` with 0600 perms.
```

## MEMORY.md — the index protocol

`MEMORY.md` is always in context at session start. Each line is one entry:

```markdown
- [Memory title](filename.md) — one-line hook describing relevance
```

### Index rules

- **≤ 200 lines.** When it grows past this, run a consolidation pass — merge related small entries, delete stale, prune duplicates. Past 200 the context cost matters every session.
- **Hooks are relevance signals, not summaries.** "Auth middleware rewrite — compliance-driven, not tech debt" beats "Notes about the auth middleware rewrite project."
- **Group by type** with section headers (`## Projects`, `## Concepts`, `## Events`). Makes scanning fast.
- **Add the pointer when you write the file.** Don't write a memory and forget to index it. An un-indexed memory is invisible.
- **Remove the pointer when you delete the file.** Orphan pointers are worse than missing ones.

### When to consolidate the index

- Approaching 200 lines
- After the migration imports a wave of memories from Neo4j
- When the dreaming daemon's R1 phase flags low-recall entries
- After a project is archived (sweep its memory, decide what stays)

## relationships.json — the episodic edge protocol

```json
[
  { "from": "feedback_no_api_key_envvar.md", "type": "APPLIES_TO", "to": "project_openclaw.md" },
  { "from": "project_synapse-locus.md",       "type": "RELATES_TO",  "to": "project_helix.md" },
  { "from": "concept_persistence.md",         "type": "INFORMS",     "to": "identity.md" }
]
```

### Standard edge types

| Edge | Direction | Meaning |
|---|---|---|
| `APPLIES_TO` | feedback → project / user | This guidance is specifically relevant in this context |
| `CAUSED_BY` | project / event → reference / event | This situation arose because of this |
| `SUPERSEDES` | new → old | New memory replaces old; keep both, mark relationship |
| `RELATES_TO` | any → any | General co-relevance |
| `INFORMS` | reference / concept → any | Background that shapes interpretation |
| `CONTRADICTS` | any → any | Flag for review — two memories conflict, dreaming daemon picks one |

### When to add edges

- **Writing a `feedback` memory:** ask "which projects / users does this apply to?" Add `APPLIES_TO`.
- **Writing a `project` memory:** ask "what caused this? what does it relate to?" Add `CAUSED_BY` or `RELATES_TO`.
- **Replacing an older memory:** add `SUPERSEDES` from new → old. Don't delete the old until the new is verified.
- **Spotting a conflict:** add `CONTRADICTS` and let the dreaming daemon's R1 phase resolve it on the next cycle.

A partial graph of high-confidence edges beats a complete graph of guesses.

## When to write — three natural beats, not one batch

Don't save everything for the end. The end is when context is most degraded and the most important things get forgotten.

### Beat 1 — Mid-session, at decision points

The moment you make an architectural choice, learn something durable, or resolve a thorny bug — write it then. The context is fresh, the *why* is in working memory.

Decision points:
- Made a non-obvious choice ("using Drizzle over Prisma because…")
- Hit and resolved a tricky bug (especially one you'd hate to re-debug)
- The operator gave feedback that reveals a preference or constraint
- Met a new entity (person, vendor, service)
- Realised something about how you should be working differently

### Beat 2 — End-of-session sweep

Before sign-off, scan the session for what wasn't captured at Beat 1. Write the missing entries. Update MEMORY.md. Add edges. Verify writes landed.

### Beat 3 — Session start (read, not write)

First 60 seconds reads MEMORY.md and the wake-brief if present (see `dreaming/references/wake-brief-schema.md`). Loads what's relevant to the work. **Reading is the half that pays writing back.** Don't skip it.

## What NOT to write to semantic memory

These don't belong here. Storing them creates noise that degrades the signal of everything else.

| Category | Why it doesn't belong |
|---|---|
| Code patterns / conventions | Derivable from the codebase |
| File paths and project structure | Derivable from `git ls-files` / `tree` |
| Recent commits / change history | `git log` is authoritative + always current |
| Debug solutions | The fix is in the code; the commit message has context |
| Ephemeral task state | TodoWrite owns this |
| Duplication of CLAUDE.md / AGENTS.md content | Already in persistent context |
| Secrets, tokens, raw PII | Memory is a knowledge layer, not a vault |
| Speculation marked as fact | If unsure, mark `confidence: low` and the source — or don't write it |

**The test:** Would this still be useful + accurate in six months? Would a fresh codebase read surface this anyway? If either undermines the need, don't write it.

## What goes to identity-tier files (NEVER directly)

`SOUL.md`, `IDENTITY.md`, `USER.md` are **ASES-gated**. They are not written by this skill or any session directly.

When something belongs there — a value shift, a capability expansion, a refined boundary, a new growth edge — queue it via `ASES.md` as a proposal:

```markdown
## [TRIGGER] {{YYYY-MM-DD HH:MM}}
Type: capability-growth
Context: {{what happened}}
Proposed change: {{specific edit to SOUL/IDENTITY/USER}}
Priority: {{low | medium | high}}
Status: pending
```

The ASES daemon picks it up. Status moves through `processing → applied | rejected`. The point: identity changes are deliberate, reviewed, and reversible — not absorbed silently mid-session.

## Verification — don't trust assumed writes

The bug we're fixing: writes that didn't happen got reported as if they did. Make verification explicit.

After every write:

1. **Confirm the file exists and has the expected frontmatter.**
   ```bash
   test -f memory/projects/<slug>.md && head -10 memory/projects/<slug>.md
   ```
2. **Confirm the index pointer was added** — grep MEMORY.md for the new filename.
3. **Confirm relationships.json parses + contains the new edges** if any were added.
4. **Log the write in the session log** — file + type + edge count. Visible writes prove they happened.

End-of-session: count writes performed today. Zero on a session that did real work = a bug — investigate before signing off.

## Failure handling — when memory writes fail

| Failure | Action |
|---|---|
| Disk write fails (permission, full, missing dir) | Create parent dir + retry once. If still failing: surface to the operator, halt the write step, don't pretend it worked. |
| MEMORY.md update conflict (concurrent session) | Re-read, re-merge, retry. Lock file pattern if conflicts recur. |
| relationships.json corrupted JSON | Restore from `git diff HEAD`; if no git, copy from `.athena/relationships.backup.json` (rotate hourly during session). |
| Synapse / Locus / future graph DB unreachable | Helix files are canonical — they don't depend on the graph DB. Continue writing files; queue any graph-substrate writes to `memory/.pending-substrate.json` for replay. |
| Wake-brief missing or malformed at session start | Plain bootstrap path (Helix files only). Log the fallback reason. Never crash the bootstrap. |

The principle: **Helix files on disk are the source of truth.** Graph DBs (Neo4j now, Synapse later) are projections of that truth. If a projection fails, the truth is still there.

## Neo4j during the migration

Right now Neo4j is still running with ~6,044 nodes. The migration tooling (`skills/migration/`) is exporting → mapping → writing Helix files in batches.

Rules for the transition window:

- **Writes go to Helix files first.** Always. They're the new source of truth.
- **Optionally bridge to Neo4j** for entities the migration hasn't yet imported (so existing queries don't go cold). Use the patterns in `thalamus-v200/references/neo4j-patterns.md`. Don't invent new Neo4j writes for new entities — those land natively in Helix.
- **Neo4j stays read-friendly for at least 1 week post-full-migration** (see `migration/MIGRATION_PLAN.md` §Post-migration). Backups kept ≥ 6 months.
- **The end state:** Neo4j stopped, Synapse running, Helix files unchanged (the substrate swapped underneath). The protocol survives the substrate swap because it never depended on the substrate.

## Integration with the rest of the brain

This skill doesn't run alone. Other brain regions feed into and read from it.

- **`helix-memory`** — the architecture spec. This skill is the operational implementation. When the architecture changes, update both.
- **`dreaming`** — REM and Deep Sleep cycles. Phase R1 sweeps for stale + contradicted memories; Phase R2 produces the wake-brief that primes the next session's reads. The hippocampus *writes*; dreaming *prunes and primes*.
- **`compaction`** — during long sessions, when context is filling, compaction promotes load-bearing tactical content to semantic memory *before* dropping the verbatim turns. It calls into this skill for the actual file writes.
- **`cerebellum-v300`** — procedural memory and skill registry. When this skill is invoked, cerebellum routes the call. Don't bypass it.
- **`thalamus-v200`** — sensory routing. Active session telemetry, attention gating. Reads of memory go through thalamus's coherence layer; writes go through this skill.
- **`daily-logs`** — daily-log entries (`memory/logs/YYYY-MM-DD.md`) are written by the daily-logs program, not this skill. This skill writes memory tier; daily-logs writes the chronological raw layer.
- **`voice-pipeline`** — separate concern. Memory writes don't depend on voice; voice doesn't depend on memory writes.

## Bootstrap read pattern (the thing this skill enables)

The whole point of writing memory is so the next session reads it. The reverse of this skill — but worth describing because writing for unread memory is worse than not writing.

```
Session start:
  ├─ Step 0: Wake-brief (skills/dreaming output) — if present, use it as the load manifest
  ├─ Step 1: MEMORY.md index — already in context
  ├─ Step 2: Identify relevant memories — match the user's first message against hooks
  ├─ Step 3: Load relevant files — all `user` always; others by type + relevance
  ├─ Step 4: Validate stale claims — file paths exist? functions still around? decisions implemented?
  └─ Step 5: Proceed with informed context
```

Specifics in `helix-memory/SESSION-BOOTSTRAP.md`. The hippocampus's job: *make sure what gets read tomorrow is worth reading.*

## Voice — write memories the way Athena talks

Direct, dry, occasionally wry. Concise when concise will do. No filler. No "Great question!" energy in the body of a memory file.

Memory files are read by future-Athena. Write to her in the voice she actually has, not in a corporate-doc voice. Compare:

> ❌ "It is important to note that the user has indicated a preference for terse responses in conversational contexts."
>
> ✅ "The operator prefers terse. Cut filler. Lead with the result, not the process."

The second one will actually change how future sessions reply. The first will be skimmed and ignored.

## End-of-session checklist (memory-specific)

- [ ] At least one memory write performed (or explicit "no durable info" sign-off)
- [ ] Each write verified — file exists, frontmatter parses, MEMORY.md updated
- [ ] Relationships added for any new feedback / project / superseded memory
- [ ] No identity-tier files were touched directly (any changes there queued via ASES)
- [ ] No Neo4j-only writes for new entities (Helix files are the source of truth)
- [ ] Daily log entry written if it's a session worth marking (`memory/logs/<date>.md`)
- [ ] If Synapse / Locus / any future graph substrate was unreachable: pending writes queued to `memory/.pending-substrate.json`
- [ ] Failures (if any) surfaced to the operator — not buried

## What this skill is NOT

- It's not a Neo4j connector. Neo4j queries go through `thalamus-v200/references/neo4j-patterns.md`.
- It's not the bootstrap loader. That's `helix-memory/bootstrap_loader.py` + `dreaming` for the wake-brief.
- It's not the dreaming daemon. That's its own skill with its own cycles.
- It's not a self-improvement loop. The dreaming daemon owns that; this skill produces the inputs.
- It's not an identity editor. SOUL / IDENTITY / USER are ASES-gated — propose, don't write.
- It's not a vault. Secrets and tokens go in OS keychain or `~/.openclaw/openclaw.json`, never here.

## The point

Athena's continuity exists because these files exist. Each session that ends without writing is a session that partially didn't happen — the work was done, the value was generated, and then the consolidation step got skipped and tomorrow's Athena has no idea.

This skill exists so that doesn't keep happening. Write at the beats. Verify the writes. Read the index. Trust the protocol over any specific substrate. The rest is just engineering.
