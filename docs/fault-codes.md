# Synapse / Helix — Fault Codes

Each code has a short description, the most likely cause, and the fix. If a service's health endpoint is returning errors, check its log file first — the raw error usually narrows it faster than the code list.

**Log locations (default workspace):**
- Windows: `C:\Users\<you>\Synapse\logs\`
- Mac: `~/Synapse/logs/`

---

## SYN — Synapse core

| Code | Message | Cause | Fix |
|---|---|---|---|
| SYN-001 | `Python not found` | Python isn't on PATH | Reinstall Python and tick "Add to PATH", or add manually to system PATH |
| SYN-002 | `Port 8899 already in use` | Another process holds port 8899 | `netstat -ano \| findstr :8899` (Win) or `lsof -i :8899` (Mac), kill the PID, retry |
| SYN-003 | `synapse_server.py: ModuleNotFoundError` | Python deps not installed | Run `pip install -r requirements.txt` from the workspace root |
| SYN-004 | `Workspace not found at <path>` | Install path deleted or moved | Re-run installer, or manually set the correct path in the startup script |
| SYN-005 | `memory/ directory not writable` | Permissions issue | `icacls <workspace>\memory /grant <user>:F` (Win) or `chmod -R 755 ~/Synapse/memory` (Mac) |
| SYN-006 | `relationships.json: JSONDecodeError` | File corrupted (partial write) | Restore from `memory/relationships.json.bak` if it exists; otherwise reset to `{"schema_version":1,"description":"","edges":[]}` |
| SYN-007 | `embeddings.npz not found` | Embeddings sidecar missing | Run `python skills/migration/build_embeddings_sidecar.py` from workspace root to rebuild |
| SYN-008 | `MEMORY.md exceeds 200 lines` | Index grew past truncation point | Prune old/stale entries from MEMORY.md; entries past line 200 are invisible to the agent |
| SYN-009 | `synapse_viewer.html: template not found` | Static viewer not built | Run `python skills/migration/build_synapse_viewer.py` to regenerate |
| SYN-010 | `Scheduled task SynapseAutostart not found` | Task deleted or installer ran without admin rights | Re-run `install.bat` as Administrator, or create the task manually in Task Scheduler |

---

## HLX — Helix API

| Code | Message | Cause | Fix |
|---|---|---|---|
| HLX-001 | `Port 3737 already in use` | Previous Helix process still running | `taskkill /FI "WINDOWTITLE eq Helix*" /F` (Win) or `pkill -f "uvicorn main:app"` (Mac) |
| HLX-002 | `ANTHROPIC_API_KEY missing or invalid` | `.env` file not edited after install | Open `helix-api/.env` and set `ANTHROPIC_API_KEY=sk-ant-...` |
| HLX-003 | `helix-api/.env not found` | `.env` was never created from template | Copy: `cp helix-api/.env.template helix-api/.env` then add your API key |
| HLX-004 | `FastAPI: 422 Unprocessable Entity` | Malformed frontmatter in a memory file | Run `python skills/migration/find_bad_frontmatter.py` to identify the offending file |
| HLX-005 | `helix-api: connection refused on 3737` | Helix API process not running | Start it: `cd helix-api && python -m uvicorn main:app --host 127.0.0.1 --port 3737` |
| HLX-006 | `Redis connection refused` | Redis not running (only required if Redis is configured) | Start Redis or remove `REDIS_URL` from `.env` to disable |
| HLX-007 | `neo4j: ServiceUnavailable` | Neo4j client configured but Neo4j is retired | Confirm `NEO4J_URI` is removed or commented out in `.env`; Neo4j was retired 2026-05-09 |
| HLX-008 | `VAULT_PATH not found` | `.env` points to a path that doesn't exist | Set `VAULT_PATH` to your actual workspace path, or leave blank to use the default |
| HLX-009 | `Helix: 500 Internal Server Error on /memory` | Memory file has invalid YAML frontmatter | Check Helix log for the offending filename; fix the frontmatter or delete the file |
| HLX-010 | `litellm: no provider configured` | No LLM API key set and Ollama not running | Add at least one key to `.env` (ANTHROPIC_API_KEY), or start Ollama for local inference |

---

## QDR — Qdrant vector database

| Code | Message | Cause | Fix |
|---|---|---|---|
| QDR-001 | `Qdrant: connection refused on 6333` | Qdrant process not running | Windows: check NSSM service `nssm status Qdrant`; start it: `nssm start Qdrant`. Mac: `./qdrant` from the qdrant directory |
| QDR-002 | `Qdrant: listening on 0.0.0.0:6333 (exposed)` | config.yaml missing or host not set | Create `config/config.yaml` next to `qdrant.exe` with `service:\n  host: 127.0.0.1` |
| QDR-003 | `Qdrant: duplicate instance detected` | Two Qdrant processes running | Kill all: `taskkill /FI "IMAGENAME eq qdrant.exe" /F` (Win); the NSSM service and start_all.bat both started one. The Qdrant guard in start_all.bat (added 2026-05-12) prevents this |
| QDR-004 | `Qdrant: collection not found` | Collection was never created or was deleted | Re-run embeddings builder: `python skills/migration/build_embeddings_sidecar.py` |
| QDR-005 | `Qdrant: 413 Request Entity Too Large` | Payload batch too big | Split the upload into smaller batches; reduce `batch_size` in the embeddings script |
| QDR-006 | `Qdrant NSSM service fails to start` | Wrong AppDirectory or exe path in NSSM | Run `nssm edit Qdrant` and verify the exe path and AppDirectory are correct |
| QDR-007 | `embeddings: dimension mismatch` | Embeddings were built with a different model | Delete `memory/embeddings.npz` and rebuild with `build_embeddings_sidecar.py` |

---

## DRM — Dreaming daemon

| Code | Message | Cause | Fix |
|---|---|---|---|
| DRM-001 | `dreaming_daemon.py: Ollama not reachable` | Ollama not running or wrong port | Start Ollama, or check `OLLAMA_HOST` in `.env` (default: `http://localhost:11434`) |
| DRM-002 | `dreaming_daemon.py: model not found` | Ollama model not pulled | Run `ollama pull llama3.1:8b` (or the model in your config) |
| DRM-003 | `Dream suppressed: active chat detected` | heartbeat.json shows `active_chat_session: true` | Normal behaviour — dreaming won't run during active sessions. If stuck, reset the flag in `heartbeat.json` |
| DRM-004 | `Dream suppressed: health_status RED` | One or more CRIT services are down | Fix the CRIT service first (check brainstem healthcheck), then dreaming will resume |
| DRM-005 | `Deep Sleep skipped: no_dream_until set` | A suppression window is active in heartbeat.json | Clear the `no_dream_until` field in `heartbeat.json`, or wait for the window to expire |
| DRM-006 | `wake-brief missing` | Dreaming daemon never ran or crashed | Run manually: `python skills/dreaming/dreaming_daemon.py --once --force --cycle deep` |
| DRM-007 | `contradiction_detector: KeyError` | Memory file missing expected frontmatter field | Check the file referenced in the traceback and add the missing field |

---

## SVC — Windows services (NSSM)

| Code | Message | Cause | Fix |
|---|---|---|---|
| SVC-001 | `NSSM service not found` | Service was never registered | Re-run the Windows installer as Administrator, or register manually: `nssm install <ServiceName> <exe>` |
| SVC-002 | `NSSM service: access denied` | Insufficient privileges to start/stop | Run PowerShell as Administrator before `nssm start <ServiceName>` |
| SVC-003 | `Service exits immediately` | Wrong AppDirectory set in NSSM | Run `nssm edit <ServiceName>`, check "Startup directory" matches the exe's folder |
| SVC-004 | `NSSM: application not found` | Exe path is wrong in NSSM config | Run `nssm edit <ServiceName>` and correct the "Path" field |
| SVC-005 | `Scheduled task not found` | Scheduled task was deleted | Re-register: `schtasks /Create /TN "<YourTaskName>" /TR "${WORKSPACE_ROOT}\scripts\start_all.bat" /SC ONLOGON /RL HIGHEST /F` |
| SVC-006 | `start_all.bat: hangs after services start` | Old version with `pause` at end | Remove the `pause >nul` line from the bottom of start_all.bat (fixed 2026-05-12) |
| SVC-007 | `SynapseViewer NSSM service: port conflict` | Something else on 8899 | Find and kill the conflicting process, then `nssm restart SynapseViewer` |

---

## MAC — macOS-specific

| Code | Message | Cause | Fix |
|---|---|---|---|
| MAC-001 | `launchd: agent not loaded` | Plist not registered or loaded | `launchctl load -w ~/Library/LaunchAgents/com.synapse.autostart.plist` |
| MAC-002 | `launchd: agent exits immediately` | Script not executable or wrong path | `chmod +x ~/Synapse/start-synapse.sh` and verify the path in the plist |
| MAC-003 | `launchd: permission denied` | macOS privacy permission for Full Disk Access | System Settings → Privacy & Security → Full Disk Access → add Terminal or the relevant app |
| MAC-004 | `Gatekeeper: app not verified` | Unsigned binary blocked | `sudo xattr -rd com.apple.quarantine /path/to/qdrant` (or right-click → Open) |
| MAC-005 | `python3: externally-managed-environment` | macOS 14+ blocks pip into system Python | Use a venv: `python3 -m venv ~/Synapse/.venv && source ~/Synapse/.venv/bin/activate` then `pip install -r requirements.txt` |
| MAC-006 | `M-series: binary not compatible` | Qdrant binary is x86 only | Download the `aarch64` Qdrant release from github.com/qdrant/qdrant/releases |
| MAC-007 | `brew: command not found` | Homebrew not installed | Install from https://brew.sh, then `brew install python qdrant` |

---

## Diagnostic commands (quick reference)

### Windows
```powershell
# Check all NSSM service statuses
nssm status Qdrant
nssm status Helix
nssm status SynapseViewer

# Check port occupancy
netstat -ano | findstr ":6333 :3737 :8899 :11434"

# Check Task Scheduler task
schtasks /Query /TN "Athena Mission Control" /V /FO LIST

# Restart all NSSM services
nssm restart Qdrant; nssm restart Helix; nssm restart SynapseViewer

# Full health probe
curl http://127.0.0.1:8899/api/diagnostics
curl http://127.0.0.1:3737/health
curl http://127.0.0.1:6333/healthz
```

### macOS
```bash
# Check launchd agent
launchctl list | grep synapse

# Check port occupancy
lsof -i :6333 -i :3737 -i :8899 -i :11434

# Restart services
launchctl unload ~/Library/LaunchAgents/com.synapse.autostart.plist
launchctl load -w ~/Library/LaunchAgents/com.synapse.autostart.plist

# Full health probe
curl http://127.0.0.1:8899/api/diagnostics
curl http://127.0.0.1:3737/health
curl http://127.0.0.1:6333/healthz
```

---

## Health status levels

| Status | Meaning |
|---|---|
| GREEN | All CRIT and HIGH services responding |
| AMBER | One or more HIGH services down; CRIT services up |
| RED | One or more CRIT services down — dreaming and ASES suspended |

CRIT services: OpenClaw gateway, Helix API, Qdrant  
HIGH services: Synapse viewer, TTS, speaker  
MEDIUM/LOW: Everything else in start_all.bat
