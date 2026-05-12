---
name: brainstem
metadata:
  version: "1"
  current-as-of: 2026-05-09
description: >
  The agent's autonomic layer — service orchestration. Owns the catalogue of every
  service that needs to be running for the rest of the brain to function (OpenClaw
  gateway, Helix API, SynapseViewer, Qdrant, Mission Control Hub, TTS, ASES daemon,
  process guard, and any additional services the operator configures). Provides start,
  stop, restart, healthcheck, and dependency-ordered boot. Replaces the start_all.bat
  one-shot script with a structured catalogue that spinal-nerves can call for repair,
  dreaming can read for context, and the operator can query for status. Activate when
  starting a session, after a reboot, when a service is down, before a deploy, or any
  time you ask "is everything running?", "boot the agent", "what's up?", "stop everything",
  "restart X service".
---

# Brainstem — Service Orchestration

> *"The brainstem keeps the body running below conscious awareness. You don't think about breathing — you just keep breathing."*

`start_all.bat` boots services in roughly the right order and then forgets about them. That works for first-boot but doesn't help when:

- A single service crashes mid-day (`start_all.bat` would restart everything, killing in-flight work)
- Spinal-nerves detects a degraded service and wants to restart just that one
- The operator asks "is everything up?" and needs an actual answer, not a guess
- A reboot interrupts services in arbitrary states and the boot order matters
- A new service is added and needs to fit into the existing topology

Brainstem is the structured replacement. `start_all.bat` becomes one consumer of brainstem (`brainstem.start_all`), but the catalogue and per-service controls are first-class.

---

## Service catalogue (the ground truth)

Every service the agent depends on is defined here. Each entry has the fields needed to start it, healthcheck it, restart it, and surface it to other layers.

> **This table is populated from `references/services.json`.** The entries below show the **schema** — replace with your own services. See `services.json.example` at the end of this section for the full data format.

| Service | Port | Process | Healthcheck | Depends on |
|---|---|---|---|---|
| `openclaw-gateway` | 18789 | `claude` CLI in subscription mode | HTTP GET 18789/health | (none — root dependency) |
| `openclaw-browser` | 18791 | OpenClaw browser-control | HTTP GET 18791/health | openclaw-gateway |
| `helix-api` | 3737 | `python ${WORKSPACE_ROOT}/helix-api/main.py` | HTTP GET 3737/health | openclaw-gateway |
| `qdrant` | 6333 | Qdrant vector DB binary or container | HTTP GET 6333/ (collections list) | (none) |
| `synapse-viewer` | 8899 | `python ${WORKSPACE_ROOT}/synapse_server.py` | HTTP GET 8899/health | helix-api |
| `<service-name>` | (configured) | `python ${WORKSPACE_ROOT}/<service>/<entry>.py` | HTTP GET (configured)/health | openclaw-gateway |
| `<tts-service>` | (configured) | TTS service script | HTTP GET (configured)/ping | (none — leaf service) |
| `<speaker-service>` | (local) | Audio output handler script | process alive + audio device available | `<tts-service>` |
| `ases-daemon` | (local) | `python ${WORKSPACE_ROOT}/athena-self-evolution/ases_daemon.py` | last-tick timestamp < 5 min old | openclaw-gateway |
| `process-guard` | (local) | Process supervisor | last-tick timestamp < 1 min old | (none — Process Guard supervises others) |
| `ollama` | 11434 | Ollama daemon (when running locally) | HTTP GET 11434/api/tags | (none — optional) |

*Configured fields:* `(configured)` means the operator sets the value in `config.json`. `(local)` means no network port — process-existence + custom probe.

This table is the human-readable view. The machine-readable source of truth lives in `references/services.json` (schema below) — the catalogue as data, not text.

---

## services.json.example — the catalogue schema

Copy this to `references/services.json` and fill in your own services. The three entries below show the three healthcheck patterns (HTTP, process-alive, and optional). Delete the comments before deploying — JSON does not support `//` comments.

```json
{
  "schema_version": "1",
  "default_workspace": "${WORKSPACE_ROOT}",
  "services": {

    "openclaw-gateway": {
      "display_name": "OpenClaw Gateway",
      "port": 18789,
      "start_command": "claude --no-banner",
      "start_cwd": "${WORKSPACE_ROOT}",
      "stop_signal": "SIGTERM",
      "graceful_timeout_sec": 10,
      "healthcheck": {
        "type": "http",
        "url": "http://localhost:18789/health",
        "expected_status": 200,
        "timeout_sec": 5
      },
      "depends_on": [],
      "log_path": "${WORKSPACE_ROOT}/logs/gateway.log",
      "auto_restart_on_failure": true,
      "max_restart_attempts": 3,
      "restart_backoff_sec": [5, 30, 120],
      "criticality": "CRIT",
      "aliases": ["gateway", "openclaw"]
    },

    "helix-api": {
      "display_name": "Helix API",
      "port": 3737,
      "start_command": "python ${WORKSPACE_ROOT}/helix-api/main.py",
      "stop_signal": "SIGTERM",
      "graceful_timeout_sec": 5,
      "healthcheck": {
        "type": "http",
        "url": "http://localhost:3737/health",
        "expected_status": 200
      },
      "depends_on": ["openclaw-gateway"],
      "log_path": "${WORKSPACE_ROOT}/logs/helix-api.log",
      "auto_restart_on_failure": true,
      "criticality": "HIGH",
      "aliases": ["helix", "memory-api"]
    },

    "qdrant": {
      "display_name": "Qdrant Vector DB",
      "port": 6333,
      "start_command": "qdrant",
      "healthcheck": {
        "type": "http",
        "url": "http://localhost:6333/collections",
        "expected_status": 200
      },
      "depends_on": [],
      "log_path": "${WORKSPACE_ROOT}/logs/qdrant.log",
      "criticality": "HIGH",
      "auto_restart_on_failure": true,
      "aliases": ["vector-db", "qdrant"]
    },

    "ases-daemon": {
      "display_name": "ASES Daemon",
      "port": null,
      "start_command": "python ${WORKSPACE_ROOT}/athena-self-evolution/ases_daemon.py",
      "stop_signal": "SIGTERM",
      "graceful_timeout_sec": 5,
      "healthcheck": {
        "type": "process-alive",
        "max_tick_age_sec": 300
      },
      "depends_on": ["openclaw-gateway"],
      "log_path": "${WORKSPACE_ROOT}/logs/ases-daemon.log",
      "auto_restart_on_failure": true,
      "criticality": "MED",
      "aliases": ["ases", "self-evolution"]
    }

  }
}
```

**Adding your own services:** append an entry following the same schema. Set `criticality` to `CRIT` (required for agent function), `HIGH` (major feature), or `MED`/`LOW` (optional/background). Run `brainstem reload` and verify with `brainstem.start <new-service>`.

---

## Boot order (dependency resolution)

Brainstem builds a DAG from the `depends_on` field and topologically sorts. Example boot order for a typical install:

```
Tier 0 (no dependencies, start in parallel):
  - openclaw-gateway
  - qdrant
  - <tts-service>
  - process-guard (already running typically)
  - ollama (if configured)

Tier 1 (after gateway up + healthchecked):
  - helix-api
  - <mission-control-hub>
  - <any-project-service>
  - ases-daemon

Tier 2 (after Tier 1):
  - synapse-viewer (needs helix-api)
  - <speaker-service> (needs <tts-service>)
  - <agent-world> (needs <mission-control-hub>)
```

Per-tier rule: every service in a tier starts in parallel; the tier completes only when *all* services either healthcheck OK or fail their max-attempt budget. Tier N+1 waits.

If a Tier 0 service marked CRIT fails to start: halt the boot, alert the operator, do not cascade-fail the dependents (they wouldn't have worked anyway). Surface the specific service + the actual error.

---

## Operations

### `brainstem.start_all`

Replaces start_all.bat. Boots the dependency graph in tier order with healthcheck gating.

```
1. Load services.json
2. Dedupe — for each service, check if it's already healthy. If yes, skip start.
3. Build DAG, topologically sort into tiers.
4. For each tier:
   a. Start every service in parallel
   b. Wait up to graceful_timeout_sec * 2 for healthchecks
   c. Any unhealthy: retry up to max_restart_attempts with backoff
   d. Any still unhealthy at tier end: log + decide (CRIT halts, others continue)
5. Emit boot summary to spinal-nerves + daily log + Telegram
```

Boot summary template:

```
Brainstem boot summary — YYYY-MM-DD HH:MM
─────────────────────────────────────────
Tier 0 (N services):
  ✓ openclaw-gateway        (1.2s, healthy)
  ✓ qdrant                  (0.9s, healthy)
  ✓ <tts-service>           (0.7s, healthy)
  ...
Tier 1 (N services):
  ✓ helix-api               (1.4s)
  ✗ <service-name>          (3 attempts failed, ECONNREFUSED on localhost:<port>)
  ...
Tier 2 (N services):
  ✓ synapse-viewer          (1.6s)
  ✓ <speaker-service>       (0.8s)

Result: N/M healthy, 1 failed (<service-name>).
Sent to: spinal-nerves (heartbeat: boot.partial), daily-log, Telegram.
```

### `brainstem.stop_all`

Reverses the boot — Tier 2 first, then Tier 1, then Tier 0. Graceful shutdown signals first; SIGKILL only after `graceful_timeout_sec` passes. CRIT services last.

### `brainstem.restart <service>`

Stop + start a single service. Doesn't cascade unless `--cascade-dependents` is passed (rare; usually only for the gateway).

### `brainstem.start <service>` / `brainstem.stop <service>`

Single-service operations. Respects dependencies (won't start a service whose deps are down).

### `brainstem.status` / `brainstem.health`

Snapshot every service's state with healthcheck results. Operator-facing. Format:

```
Brainstem health — YYYY-MM-DD HH:MM:SS
─────────────────────────────────────────
✓ openclaw-gateway       :18789  uptime 2h 14m
✓ helix-api              :3737   uptime 2h 13m
✓ qdrant                 :6333   uptime 2h 14m
✗ <service-name>         :<port> DOWN (last seen 6m ago)
  ...

N/M healthy. <service-name> needs investigation — last log line in
${WORKSPACE_ROOT}/logs/<service-name>.log:
   [YYYY-MM-DD HH:MM:SS] <error>
```

### `brainstem.reload`

Re-read services.json. Useful when a service is added without restart.

### `brainstem.diagnose <service>`

Deep probe: log tail, port-listening confirmation, healthcheck round-trip, dependency chain check, recent restarts, last-known-good time. Output is the bundle spinal-nerves' fault classifier reads.

---

## Operator-facing affordances

| Phrase | Effect |
|---|---|
| `boot` / `start everything` | `brainstem.start_all` |
| `what's up?` / `status` | `brainstem.status` |
| `restart <service>` / `restart <alias>` | `brainstem.restart <service>` |
| `stop <service>` | `brainstem.stop <service>` |
| `why is <service> down?` | `brainstem.diagnose <service>` |
| `shut down` / `stop everything` | `brainstem.stop_all` (with confirmation) |
| `reload services` | `brainstem.reload` |
| `full reboot` | `stop_all` → `start_all` (with confirmation; preserves session state) |

Aliases per service so the operator can use natural names: defined in services.json's `aliases` field.

---

## Integration with spinal-nerves

Brainstem and spinal-nerves are paired. Each owns half of the service-health story:

- **Brainstem** owns: how to start, how to stop, what depends on what, what counts as healthy
- **Spinal-nerves** owns: detection of degraded health, decision to repair, calling brainstem to act

The handoff:

```
spinal-nerves sensor:        <service>.healthcheck failing for 5 minutes
spinal-nerves classifier:    fault `service.down`, severity HIGH
spinal-nerves playbook:      call brainstem.restart <service>
brainstem:                   stop, start, healthcheck, report
spinal-nerves verifier:      sensor green again? if yes, log + done. if no, escalate.
spinal-nerves Helix-write:   event memory `service.<service>.outage_<timestamp>` with resolution
```

So the operator never needs to manually restart a service that brainstem can — spinal-nerves catches it, brainstem fixes it, the fix becomes part of the graph.

---

## Integration with dreaming

Dreaming reads `brainstem.status` snapshots periodically. Patterns it can detect:

- Service X has crashed N times this week → surface in synthesis as a candidate for ASES capability-update
- Boot time trend rising → underlying disk / network issue?
- A specific service drains memory faster than it should over its lifetime → leak signal
- The operator keeps manually restarting service Y → brainstem's auto-restart for Y is off when it shouldn't be?

These observations land in dreaming's longitudinal output and feed back into spinal-nerves' fault taxonomy.

---

## Integration with atlas

Atlas should list `brainstem` under Brain Regions. The "Infrastructure" section of atlas already lists ports — those should reference services.json as source of truth, with atlas's table being the human-readable view.

---

## What brainstem does NOT do

- Does NOT modify the services themselves (their code, configs). Service code lives in their own repos / scripts. Brainstem only starts, stops, and observes.
- Does NOT install software. If a service's binary is missing, brainstem reports the gap; the operator installs.
- Does NOT manage credentials. Token rules from INFRA.md still apply — secrets in keychain or `.openclaw/openclaw.json`, not in services.json or env vars.
- Does NOT restart the operator's user-facing apps (browser, editor, Telegram client). It's the back end.
- Does NOT auto-update services or their dependencies. That's a deliberate human decision.

---

## Failure modes

| Failure | Detection | Recovery |
|---|---|---|
| services.json malformed | Parse fail on load | Use last-known-good cached copy; alert the operator; refuse to boot |
| A service's start_command is invalid | Process spawn fails immediately | Mark service as `start_error` with the actual error; continue boot for others; alert |
| A service starts but never healthchecks | Healthcheck timeout repeatedly | Mark `unhealthy`; alert the operator; fall back to "start_command worked but service not responding" — usually a config issue at the service end |
| Boot tier ordering causes a deadlock | DAG cycle detected at sort time | Refuse to boot; report the cycle (almost certainly a `depends_on` typo) |
| Service killed by external process | Process disappears | spinal-nerves detects; calls `brainstem.start <service>` |
| Multiple services crash simultaneously | spinal-nerves cross-region correlation | Halt auto-restart cascade; alert "something bigger is wrong"; let the operator diagnose |
| Brainstem itself crashes | Process Guard supervises (or systemd-style watchdog) | Auto-restart of brainstem; spinal-nerves verifies brainstem is back |

---

## services.json maintenance

Editing rules:

- **Adding a service**: append entry; add aliases; specify dependencies; declare healthcheck. Run `brainstem.reload` and verify with `brainstem.start <new-service>`.
- **Removing a service**: delete entry, remove from any other entries' `depends_on`. Stop the running process if needed.
- **Changing a port**: update services.json AND services.json's `aliases` AND the service's own config. brainstem doesn't change service configs.
- **Reordering dependencies**: edit `depends_on` arrays. Brainstem re-sorts on next boot.

Source-control services.json. It's a runtime contract — version it.

---

## References

- `references/services.json` — canonical service catalogue (data)
- `references/boot-protocol.md` — DAG resolution + tier-by-tier startup detail
- `references/healthchecks.md` — healthcheck types (http, tcp, process-alive, custom-probe) and per-service overrides
- `references/integration.md` — how brainstem hooks spinal-nerves, dreaming, atlas, daily-logs

External pointers:
- `/skills/spinal-nerves/SKILL.md` — sister skill (detection + repair); calls brainstem
- `/skills/dreaming/SKILL.md` — reads brainstem.status for trend analysis
- `/skills/atlas/SKILL.md` — references the service table
- `/INFRA.md` — port catalogue (cross-referenced with services.json)
- `/skills/voice-pipeline/...` — depends on the configured TTS service and speaker service
- start_all.bat (legacy) — replaceable by `brainstem.start_all`; can stay as a thin wrapper

---

*Brainstem keeps the lights on. Everything else thinks because brainstem doesn't have to.*
