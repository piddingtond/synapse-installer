---
name: spinal-nerves
metadata:
  version: "2"
  evolved-from: "v1 (2026-05-09 morning)"
  current-as-of: 2026-05-09
description: >
  Athena's continuous fault-finding and repair layer — proprioception for the brain plus
  the gateway plus every service in brainstem's catalogue. v2 adds five depth extensions
  (self-test mode with synthetic probes, stuck-loop detection, predictive faults via
  trend extrapolation, identity deep validation with content hashing, token budget
  tracking) AND deep Helix integration — every fault becomes a queryable Helix event
  memory, every recurring pattern becomes a concept memory, the entire fault history is
  a first-class part of the brain's graph instead of a sidecar JSONL log. Sensors run
  across every brain region, every service in brainstem's catalogue, the OpenClaw
  gateway, the Helix file tree, disk, and network. Detected faults run their matching
  playbook (auto-fix where safe, escalate otherwise). Pre-flight checks before any
  risky operation. Trend detection feeds dreaming's longitudinal mode. Activate always
  (background heartbeat) and on demand for "Athena, what's wrong?", "system health",
  "diagnose", "before we ship", "pre-flight", "has this happened before", "show me the
  fault history".
---

# Spinal-Nerves v2 — Defence in Depth + Memory Integration

> *"v1 watched. v2 watches, predicts, probes, remembers, and connects."*

v1 was a strong starting point: ~40 sensors across brain + gateway + Helix + disk + network, fault taxonomy with severity and playbooks, pre-flight checks, alert templates. v1 caught problems but didn't actively prove things were working, didn't see them coming, and stored its history in a sidecar log no one ever read.

v2 adds:

1. **Self-test mode** — synthetic probes that actively prove health, not just observe it
2. **Stuck-loop detection** — catches the agent-in-a-loop failure no single skill can see
3. **Predictive faults** — projection-based alerting, not threshold-based
4. **Identity deep validation** — content hash + ASES trace, not just mtime
5. **Token budget tracking** — per-session and per-day cost projection
6. **Helix integration** — faults are now first-class memory entities. Queryable, durable, connected.

Plus full integration with **brainstem** for service-layer repair: spinal-nerves detects a service is down, brainstem restarts it, spinal-nerves verifies and writes the result to the graph.

---

## Architecture (v2)

```
                 HEARTBEAT (every 60s)
                        │
          ┌─────────────┼─────────────┐
          ▼             ▼             ▼
      OBSERVE        PROBE         PROJECT
      (passive       (synthetic    (trend
       sensors —     transactions  extrapolation —
       v1)           — NEW v2)     NEW v2)
          │             │             │
          └─────┬───────┴─────────────┘
                ▼
        ┌───────────────────────┐
        │   FAULT CLASSIFIER    │  ← matches readings to fault taxonomy
        └───────────────────────┘
              │           │
              ▼           ▼
        ┌──────────┐  ┌──────────────┐
        │ PLAYBOOK │  │ ESCALATE +   │
        │ runner   │  │ ALERT        │
        │          │  │              │
        │ may call │  │ Telegram +   │
        │ brainstem│  │ daily log +  │
        └──────────┘  │ wake-brief   │
              │       └──────────────┘
              └─────────┬────────────┘
                        ▼
        ┌───────────────────────────────────┐
        │  HELIX MEMORY WRITE (NEW v2)      │
        │                                   │
        │  - event memory per fault         │
        │  - concept memory per pattern     │
        │  - relationships to affected     │
        │    systems                        │
        │  - linked playbook execution      │
        └───────────────────────────────────┘
                        │
                        ▼
        ┌───────────────────────────────────┐
        │  Trend tracker reads metrics +    │
        │  reads graph history → feeds      │
        │  dreaming longitudinal            │
        └───────────────────────────────────┘
```

The v1 sensor layer is intact. v2 adds Probe (active) and Project (predictive) lanes feeding the same classifier. The output writes to the graph as well as the sidecar log.

---

## v1 sensors (preserved)

All ~40 v1 sensors continue to run on their cadences. Categories:

- **Gateway** — bolt port, claude API, auth mode, env-var clean, credit balance, token rules, path junction
- **Helix files** — encoding, frontmatter, MEMORY.md size, orphan edges, duplicate slugs, stale memories, contradictions, staging overflow, pending substrate
- **Skills** — registry, references, duplicates, conflicts, unused, errored
- **Identity** — soul-mtime, identity-mtime, user-mtime, ases-queue-age (v2 *enhanced* — see below)
- **Dream cycles** — deep-sleep freshness, rem cadence, synthesis freshness, longitudinal freshness, wake-brief freshness, partial-state-stuck
- **Compaction** — tuning survival, failure streak, session buffer size, partial files
- **Voice + Telegram** — pipeline up, TTS quota, bot reachable, last message flow
- **Disk + network** — drive free space, writable, default gateway pingable
- **Process / service** — neo4j-stopped (still verifies it stays stopped), openclaw-up, ollama state, dream daemon

v2 adds new categories below.

---

## NEW: Self-test mode (active probes)

Observation can lie — a healthcheck endpoint can return 200 while the service silently produces wrong output. Self-tests do round-trip verification.

### Probes

| Probe | What it tests | Cadence |
|---|---|---|
| `probe.memory-roundtrip` | Write a synthetic memory → read back via search → delete. Verifies hippocampus + Helix + the index. | hourly |
| `probe.gateway-roundtrip` | Send a known prompt to the gateway → assert known structure of reply. Verifies Claude API auth + gateway routing. | hourly |
| `probe.voice-roundtrip` | Generate TTS for "test" → assert audio file produced + non-zero length. Verifies athena-tts-service + athena-speaker. | daily |
| `probe.telegram-roundtrip` | Send a test message to a hidden test channel → confirm delivery via getUpdates. Verifies token + bot health. | daily |
| `probe.qdrant-roundtrip` | Insert a test vector → query for it → assert correct match → delete. Verifies vector layer end-to-end. | hourly |
| `probe.skill-load` | Load each skill's SKILL.md and parse frontmatter. Catches frontmatter regressions before a skill is invoked for real. | daily |
| `probe.dream-cycle` | Manually trigger a tiny REM cycle on a known seed → verify outputs land in `dreams/`. | weekly |
| `probe.compaction` | Compact a synthetic 50-turn buffer → verify summary + memory artifacts produced. | weekly |
| `probe.brainstem-restart` | Restart a non-critical service via brainstem → verify it comes back healthy → log timing baseline. | weekly |

Each probe writes its result to `memory/spinal-nerves/probe-results.jsonl` for trend tracking. Failures generate faults the same way passive sensors do.

Synthetic data is tagged so it never pollutes real memory or fires real alerts. Test memory is deleted at end of probe; test telegram messages go to a hidden test channel.

See `references/probes.md` for per-probe implementation.

---

## NEW: Stuck-loop detection

Catches an agent-in-a-loop failure that no single skill can see. Uses cerebellum's execution log (every skill invocation, every tool call, every reply Athena produces) plus the gateway's transcript history.

### Detection signals

- **Same operation, same input, retried** — sliding window of last 20 operations; if the same `(skill, args_hash)` appears 3+ times within 5 minutes without the underlying state advancing, that's a loop.
- **Same error class repeating** — same error string from same call site appears 3+ times.
- **Reply substring repetition** — Athena's outgoing replies contain near-duplicate substrings (cosine > 0.92) within a 6-message window. She's saying the same thing in different words.
- **Token use without progress** — token count rises without any artifact written, no skill invocation, no tool call returning useful data, no decision recorded. Pure deliberation with no output for 15+ minutes.

### Response

When stuck-loop fires:

1. **Pause the offending operation** — set a flag the next iteration of cerebellum reads to skip the loop.
2. **Surface the loop to Athena's working context** — explicit message in the conversation: *"[spinal-nerves] You've tried `<op>` 3 times with the same input. The loop is detected. Try a different approach or escalate to the operator."*
3. **Record the loop as a Helix event memory** (see Helix Integration below) — so future-Athena can recognise the same pattern.
4. **Alert the operator** at MED severity if loop persists > 10 min after the surface; HIGH if > 30 min.

Stuck-loop detection runs in the heartbeat at 60-second cadence. False-positive cost is low (one extra "are you stuck?" prompt); false-negative cost is high (an hour of wasted tokens spinning).

See `references/stuck-loop.md`.

---

## NEW: Predictive faults

Threshold-based alerting fires after the breach. Predictive alerting fires before. Same data, different math.

### How it works

For metrics that change monotonically or follow trends:

- **Disk space** — sample free space hourly; linear regression on last 24 hours; alert when projected breach is < 12 hours away
- **MEMORY.md line count** — sample every dream cycle; project to 200-line limit; alert when projected breach < 7 days away
- **Token budget per session** — sample per-turn; project to context window limit; alert when projected breach < 10 turns away
- **ASES queue depth** — sample per-day; alert if growing > 5 / week without applies
- **Compaction promotion-survival rate** — alert when 7-day moving average crossing below 0.5 (downward trend, not just current low)
- **Service uptime trends** — service that's restarted ≥ 3 times in 24h is showing instability; alert before the next crash forces a rebuild

Each predictive sensor has a confidence band — wider band → looser alert. Don't fire if R² of the regression is < 0.6 (data too noisy to project).

### Predictive alert format

```
[PRED-HIGH] disk.workspace-projected-full
Current free: 14.2 GB on ${WORKSPACE_ROOT}
Trend: -0.6 GB / hour over last 24h (R²=0.81)
Projected full: ~20h from now (YYYY-MM-DD HH:MM)
Recommended action: run cleanup playbook now (logs older than 30d, dream products older than 90d, staging memory).
```

The "recommended action" comes from the predictive sensor's pairing with a remediation playbook — same model as reactive faults, just called earlier in the trajectory.

See `references/predictive-faults.md` for the regression library + per-sensor configurations.

---

## NEW: Identity deep validation

v1 watched mtime on SOUL.md, IDENTITY.md, USER.md. mtime can be preserved by a file editor that touches and restores. v2 hashes the content.

### How it works

- On every successful ASES proposal apply, hash the resulting file (SHA-256) and write to `memory/spinal-nerves/identity-manifest.json`
- Every hour, re-hash SOUL.md, IDENTITY.md, USER.md and compare to the manifest's last-applied entry
- Mismatch → CRIT fault: `identity.unauthorized-edit`
  - Restore from last-ASES-applied snapshot (kept in `~/.openclaw/workspace/.identity-snapshots/<sha>.md`)
  - Halt session
  - Alert the operator: *"Unauthorized identity-tier edit detected on <file>. Restored from ASES-applied snapshot. The session is paused. Investigate before resuming."*

Identity-snapshot retention: keep the last 30 ASES-applied versions. Older trimmed automatically (per snapshot retention policy in config.json).

This catches the failure mode where SOUL/IDENTITY get edited outside the gate (a save-from-the-wrong-tool, a corruption, a rogue script). v1 saw the mtime change. v2 sees that the *content* changed in a way the gate didn't authorize.

See `references/identity-validation.md`.

---

## NEW: Token budget tracking

Token costs accumulate silently. v2 tracks them.

### Per-session

- Sample input + output token counts per turn
- Project session-total to context window limit (e.g., "at this rate, you'll hit 100k tokens in ~30 turns")
- Alert at 70% of context window: trigger compaction proactive mode
- Alert at 90%: trigger compaction aggressive mode + the operator-facing notification
- Alert at runaway pattern (token use > 10x rolling average): possible loop or hallucination — investigate

### Per-day / per-month

- Aggregate tokens used across all sessions (gateway log)
- Alert when daily projected to exceed configured budget
- Alert on any single session > 200k tokens (suspicious unless intentional research)
- Daily summary in the daily log: "tokens used today: in 87k / out 22k; ~$X estimated cost; 14% above 30-day average"

### Configuration

`memory/spinal-nerves/token-budget.json`:

```json
{
  "context_window_size": 200000,
  "compaction_proactive_pct": 0.70,
  "compaction_aggressive_pct": 0.90,
  "daily_input_budget": 500000,
  "daily_output_budget": 100000,
  "monthly_budget_alerts_at_pct": [0.5, 0.8, 0.95],
  "session_runaway_factor": 10.0
}
```

See `references/token-budget.md`.

---

## NEW: Helix integration — faults as memory

The headline architectural change in v2. Every detected fault writes through `hippocampus` to the Helix graph. Fault history becomes queryable, durable, connected.

### Per-fault: an event memory

```markdown
---
name: Fault — gateway.env-var-poisoned — 2026-05-07T19:14
description: Gateway hit credit-low because ANTHROPIC_API_KEY env var was set; auto-fix unset + restarted
type: event
decay: slow
created: 2026-05-07T19:14:23Z
tags:
  - spinal-nerves
  - fault
  - gateway
  - env-var
  - severity-CRIT
relationships:
  - type: CAUSED_BY
    target: concept_token_rules.md
  - type: APPLIES_TO
    target: project_openclaw.md
  - type: RELATES_TO
    target: lessons.md
---

Sensor `gateway.env-var-clean` reported user-scope env var present.
Severity: CRIT.
Playbook: gateway.env-var-poisoned (auto-run).
Outcome: env var unset (user scope), gateway restarted in subscription mode, sensor green.
Resolution time: 47 seconds from detection to verified-healthy.

## Repair steps taken
- [Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $null, "User")
- Stop-Process for gateway PID 12848
- Start-Process claude --no-banner
- Verified bolt port listening + auth mode = subscription

## Same fault history (last 90d)
- (none)

This was the first occurrence in the manifest.
```

Filenames: `memory/events/fault_<fault-id>_<timestamp>.md` — slugged predictably so they're greppable.

### Per-recurring-pattern: a concept memory

When the same fault fires N+ times (default 3) in a configurable window (default 30 days), spinal-nerves automatically promotes a `concept` memory describing the pattern:

```markdown
---
name: Pattern — Daily-logs CP1252 encoding
description: The daily-logs program writes Windows-1252 instead of UTF-8 (em-dash byte 0x97), breaking parsers
type: concept
decay: slow
created: 2026-05-09T03:45:00Z
tags:
  - spinal-nerves
  - pattern
  - encoding
  - daily-logs
relationships:
  - type: APPLIES_TO
    target: project_daily_logs.md
  - type: RELATES_TO
    target: fault_helix_bad_encoding_2026-05-07T22-39.md
  - type: RELATES_TO
    target: fault_helix_bad_encoding_2026-05-08T03-47.md
  - type: RELATES_TO
    target: fault_helix_bad_encoding_2026-05-09T01-12.md
---

The daily-logs program (`skills/daily-logs/Daily Log Entry.prog`) is producing files
in Windows-1252 instead of UTF-8. The em-dash character renders as byte 0x97 instead
of UTF-8's 0xE2 0x80 0x94, which breaks any tool that reads the files with strict
UTF-8 (migration_doctor, frontmatter parsers, vector indexers).

**Why:** The Python script likely opens files without `encoding='utf-8'` argument,
so Python defaults to the system locale on Windows (often cp1252).

**How to apply (fix):** Patch the daily-logs program to always open with explicit
`encoding='utf-8'` and `newline=''`. Until then, spinal-nerves' `helix.bad-encoding`
sensor + `helix.encoding-fix` playbook re-encodes detected files automatically.

**Recommended ASES proposal:** capability-update — fix daily-logs program to write
UTF-8 natively.
```

This concept memory is now part of MEMORY.md's index. the operator (or future-Athena) can search for "encoding pattern" or "daily-logs issue" and find it instantly.

### What the graph integration enables

the operator-callable queries that didn't exist in v1:

| Phrase | Effect |
|---|---|
| `Athena, has this happened before?` (after a fault) | Query graph for events with same fault-id; return count + last occurrence |
| `Athena, show me all gateway faults this month` | Query events tagged `gateway` + date range |
| `Athena, what patterns are recurring?` | List `concept` memories tagged `pattern` |
| `Athena, what's our worst-offending fault?` | Aggregate event counts; top N |
| `Athena, when did we last have a clean week?` | Find longest gap between fault events |
| `Athena, how did we fix X last time?` | Find most recent event for fault X; read repair-steps section |

Implementation: the same hippocampus write path; the same MEMORY.md index update; the same `relationships.json` edge addition. Spinal-nerves uses the standard memory-write protocol — it doesn't get special treatment.

See `references/helix-integration.md`.

---

## Updated fault taxonomy (v2 additions)

New entries on top of v1's:

| Fault ID | Severity | Sensor | Playbook |
|---|---|---|---|
| `loop.same-op-repeating` | MED→HIGH | stuck-loop | Pause op, surface to context, alert if persistent |
| `loop.error-class-repeating` | MED | stuck-loop | Surface, recommend tactic switch |
| `loop.token-use-without-progress` | HIGH | stuck-loop | Force compaction, alert |
| `pred.disk-fill-imminent` | HIGH | predictive | Run cleanup playbook proactively |
| `pred.memory-md-bloat-imminent` | MED | predictive | Trigger consolidation pass via dreaming |
| `pred.token-runaway` | HIGH | predictive | Force aggressive compaction; review session for loop |
| `pred.service-instability` | MED | predictive | Alert; suggest investigation |
| `identity.hash-mismatch` | CRIT | identity-deep | Restore from snapshot, halt session, alert |
| `probe.memory-roundtrip-failed` | HIGH | self-test | Run hippocampus diagnostics; check disk; alert |
| `probe.gateway-roundtrip-failed` | CRIT | self-test | Run gateway repair playbook |
| `probe.voice-roundtrip-failed` | HIGH | self-test | Restart voice services via brainstem |
| `probe.qdrant-roundtrip-failed` | HIGH | self-test | Restart qdrant via brainstem; rebuild index if persistent |
| `service.<name>.down` | varies | brainstem-status | `brainstem.restart <service>` |
| `service.<name>.unhealthy-but-up` | varies | healthcheck | `brainstem.restart <service>` |
| `service.<name>.repeated-restart` | HIGH | restart counter | Alert; halt auto-restart; require manual investigation |

See `references/fault-taxonomy.md` for the full v2 list with playbook IDs.

---

## Pre-flight checks (v2 — same shape, deeper readings)

Pre-flight semantics from v1 unchanged: GO / CAUTION / NO-GO. v2 strengthens by reading:

- All passive sensors (v1)
- Most-recent probe results (NEW v2)
- Predictive sensor projections (NEW v2)
- Identity manifest match (NEW v2)
- Brainstem service status (NEW v2)

Required for: deploys, migrations, ASES applies, mass rewrites, service stops, schema changes.

Stronger pre-flight output:

```
[pre-flight: deploy <your-project-name>]

Sensors:
  ✓ helix.encoding         all UTF-8
  ✓ helix.frontmatter      all valid
  ✓ identity.hash-match    SOUL/IDENTITY/USER manifest match
  ⚠ helix.memory-md-size   183/200 (CAUTION — close to consolidation limit)
  ✓ probe.gateway          last successful 7m ago
  ✓ probe.voice            last successful 14m ago

Predictions:
  ✓ disk.workspace-free    48 GB; trend stable
  ⚠ token.daily-projected  78% of budget; light caution

Brainstem services:
  ✓ all services healthy

Recent faults (last 24h):
  none

Verdict: CAUTION (1 sensor yellow + 1 prediction yellow). Safe to proceed.
Proceed? (y/N)
```

NO-GO becomes more decisive — identity hash mismatch, recent CRIT fault unresolved, or any probe failure forces NO-GO regardless of other signals.

---

## Trend detection (v2 — graph-aware)

v1 stored metrics in `memory/spinal-nerves/metrics.jsonl` and rolled them up daily. v2 keeps that for fast access AND queries the graph for graph-aware analyses:

- "How many gateway faults this month?" — count event memories tagged `gateway` + date range
- "Is fault X getting more frequent?" — compute per-week event count; trend
- "What faults co-occur?" — find events within 5-minute windows; co-occurrence graph
- "Which playbooks are succeeding?" — match playbook execution events to verification status

These analyses feed dreaming v3's longitudinal mode automatically (the longitudinal phase reads spinal-nerves event/concept memories the same way it reads any other memory).

See `references/trend-detection.md` for the query catalogue.

---

## Alerts (v2 — same shape, with link backs)

Same channel hierarchy as v1 (CRIT → Telegram + voice + daily-log + wake-brief banner; HIGH → Telegram-if-active + daily-log + banner; etc.).

v2 adds **link-backs**: every alert includes a pointer to the Helix event memory.

```
[CRIT] gateway.env-var-poisoned

ANTHROPIC_API_KEY env var was set; gateway hit credit-low.
Auto-fix: unset (user scope), restarted in Max-plan auth mode.
Status: green now.

→ Event memory: memory/events/fault_gateway_env-var_2026-05-09T07-14.md
→ Pattern: 1st occurrence (no concept memory yet)

Investigate: where the env var got set.
Recommended next step: `Athena, has this happened before?` for context.
```

The link-back makes the operator's recovery flow seamless: alert → investigate → query graph → see context → decide. No copy-paste, no "where did I see that file…"

---

## Recovery operations (the operator-callable, v2)

v1 affordances retained, plus new ones for the Helix integration:

| Phrase | Effect |
|---|---|
| `Athena, system check` | Run all sensors + probes now; one-screen status |
| `Athena, what's wrong?` | Same; alias |
| `Athena, has this happened before?` | After a fault: query graph for matching events |
| `Athena, fault history this month` | Query events filtered by date |
| `Athena, what patterns are recurring?` | List `concept` memories tagged `pattern` |
| `Athena, when did we last have X fault?` | Find most recent event for fault X |
| `Athena, how did we fix X?` | Read most recent X event; show repair steps |
| `Athena, run probes` | Trigger all self-tests now |
| `Athena, project disk` | Show disk-space prediction |
| `Athena, identity check` | Hash-validate SOUL/IDENTITY/USER against manifest |
| `Athena, identity recovery` | Restore from snapshot if mismatch |
| `Athena, replay incidents` | Show last N events with their resolutions |
| `Athena, pre-flight <op>` | Run pre-flight without committing |
| `Athena, sensor on/off <id>` | Toggle a flapping sensor (auto-re-enable in 24h) |
| `Athena, show me the fault graph for X` | Render event + concept relationships for system X |

---

## Integration

### With brainstem (the new sister)

Brainstem owns service start/stop/healthcheck. Spinal-nerves:

- Reads `brainstem.status` as one of its sensor sources
- When a service fault fires, calls `brainstem.restart <service>`
- Verifies via post-restart healthcheck before clearing the fault
- Writes the resolution as an event memory linked to the service's project memory

### With dreaming v3

- Spinal-nerves event memories feed dreaming's R1 (completed-task reflection) and longitudinal mode
- Dreaming surfaces patterns spinal-nerves is too narrow to see ("every Friday, voice goes shaky" — the operator's network usage on Fridays?)
- Dreaming's longitudinal output can recommend ASES proposals for systemic fault fixes (e.g., "fix the daily-logs program at source instead of treating each instance")

### With compaction v2

- Compaction emits heartbeats; spinal-nerves catches mid-run failures
- Compaction's tuning record (promotion survival) is read by `compact.tuning-degraded` sensor
- Stuck-loop detection prevents Athena from triggering compaction in a loop

### With hippocampus

- Every fault event memory writes through hippocampus discipline (Helix protocol, atomic, MEMORY.md update, edges)
- No special path — standard write-protocol obedience

### With cerebellum

- Cerebellum execution log is the input for stuck-loop detection
- Skill-error sensor reads cerebellum's per-skill error counts
- Faulty skills get demoted via cerebellum's promotion-demotion mechanism

### With ASES

- Spinal-nerves can *propose* identity-touching ASES proposals (for systemic fixes) — never apply
- Identity-deep validation is the highest-priority sensor class
- Patterns that recur enough times trigger an ASES proposal automatically (with confirmation requirement)

### With atlas

- Atlas lists spinal-nerves under Brain Regions (already does)
- v2 adds: atlas's "infrastructure" pointer references brainstem's services.json as canonical for service ports

---

## Failure modes (v2)

v1 modes preserved. v2 additions:

| Failure | Detection | Recovery |
|---|---|---|
| Probe writes pollute real memory | tag mismatch on read | All probe-tagged memories deleted; alert |
| Predictive sensor bad regression | R² < 0.6 sustained | Disable that predictor's alerts; fall back to threshold-only |
| Identity manifest corrupted | parse fail | Restore from previous version; halt identity-related operations until restored |
| Token budget tracker counter desync | cross-check with gateway log | Reset from gateway log; flag the gap |
| Helix integration write fails | hippocampus reports failure | Fall back to JSONL-only mode (v1 behavior); alert on persistent failure |
| Stuck-loop false positive (operation IS supposed to retry) | the operator marks "expected" | Add to allowlist for that op pattern |
| Alert flood (cascade of correlated faults) | > 5 CRIT alerts in 5 min | Suppress further alerts of same family; emit one meta-alert "cascade detected, see fault graph" |

---

## Configuration (v2)

`memory/spinal-nerves/config.json`:

```json
{
  "schema_version": "2",
  "heartbeat_interval_sec": 60,
  "sensors_enabled": ["all"],
  "probes_enabled": ["all"],
  "predictive_enabled": ["all"],
  "alert_channels": {
    "crit": ["telegram", "voice", "daily-log", "wake-brief-banner"],
    "high": ["telegram-if-active", "daily-log", "wake-brief-banner"],
    "med":  ["daily-log", "weekly-summary"],
    "low":  ["monthly-longitudinal"]
  },
  "alert_dedupe_hours": 4,
  "quiet_hours": ["23:00-08:00"],
  "playbook_auto_run": true,
  "playbook_max_attempts": 2,
  "preflight_required_for": [
    "deploy", "migration", "ases-apply", "mass-rewrite", "service-stop", "schema-change"
  ],
  "helix_integration": {
    "enabled": true,
    "fault_event_decay_default": "medium",
    "fault_event_decay_crit": "slow",
    "pattern_promote_threshold": 3,
    "pattern_promote_window_days": 30
  },
  "predictive": {
    "min_r_squared": 0.6,
    "regression_lookback_hours": 24
  },
  "stuck_loop": {
    "same_op_window_min": 5,
    "same_op_threshold": 3,
    "reply_substring_window": 6,
    "reply_substring_similarity": 0.92,
    "no_progress_window_min": 15
  }
}
```

---

## What v2 spinal-nerves does NOT do (still)

- Does NOT modify SOUL/IDENTITY/USER directly (ASES-gated)
- Does NOT auto-apply ASES proposals it generates
- Does NOT silence alerts during quiet hours for CRIT
- Does NOT fix ambiguous faults (escalates instead)
- Does NOT replace dreaming's longitudinal — they're complementary at different time scales
- Does NOT export incident data to external services
- Does NOT modify service code (brainstem doesn't either)

---

## References (v2)

- `references/fault-taxonomy.md` — full v2 fault catalogue
- `references/sensors.md` — passive sensor implementation per check (v1 retained)
- `references/probes.md` — synthetic probes per check (NEW)
- `references/predictive-faults.md` — projection logic per metric (NEW)
- `references/stuck-loop.md` — detection logic + heuristics (NEW)
- `references/identity-validation.md` — content hashing + ASES manifest (NEW)
- `references/token-budget.md` — token tracking (NEW)
- `references/helix-integration.md` — fault → event/concept memory schema (NEW — the v2 headline)
- `references/playbooks/` — one .md per fault ID with full repair recipe (v2 adds new ones)
- `references/preflight.md` — pre-flight protocol per operation type (v2 — deeper)
- `references/trend-detection.md` — metrics + graph-aware queries (v2)
- `references/alerts.md` — alert templates + privacy + link-backs (v2)
- `references/integration.md` — how spinal-nerves hooks brainstem, dreaming, compaction, hippocampus, cerebellum, ASES, atlas

External pointers:
- `/skills/atlas/SKILL.md` — system map
- `/skills/brainstem/SKILL.md` — service catalogue + restart calls
- `/skills/dreaming/SKILL.md` — longitudinal reads spinal-nerves memories
- `/skills/compaction/SKILL.md` — emits heartbeats; reads pre-flight
- `/skills/hippocampus/SKILL.md` — write-path discipline
- `/skills/cerebellum-v300/SKILL.md` — execution log + skill registry
- `/INFRA.md` — token rules + path-junction lessons (sensor inputs)
- `/ASES.md` — proposal queue
- `/MEMORY.md` — index that includes fault events + pattern concepts

---

*v1 caught the trip. v2 sees it coming, proves the floor is solid before the next step, remembers every previous fall, and connects them into a map of where the floor is weakest.*
