# Synapse + Helix — Installation Guide

**Synapse** is an AI memory and cognition system. It gives your AI companion a persistent brain — long-term memory, dream cycles for consolidation, and a live dashboard to see it all. **Helix** is the memory API that Synapse runs on top of.

This package installs both in one step.

---

## Before you begin — pre-installation checklist

Work through this list before running the installer. Each item takes only a few minutes.

### 1. Python 3.10 or newer

Open a terminal (Command Prompt on Windows, Terminal on Mac) and type:

```
python --version
```

If you see `Python 3.10.x` or higher, you're good. If not, or if Python isn't found at all:

- **Windows / Mac**: Download from [python.org/downloads](https://python.org/downloads) and run the installer. On Windows, tick **"Add Python to PATH"** during setup.
- **Mac (alternative)**: `brew install python`

### 2. An Anthropic API key

Synapse uses Claude (Anthropic's AI) as its brain. You need an API key.

1. Go to [console.anthropic.com](https://console.anthropic.com) and sign in or create an account.
2. Click **API Keys** → **Create Key** → copy it somewhere safe.

You'll paste this into a config file after installation — don't lose it.

### 3. Ollama (for dream cycles)

Dreaming lets Synapse consolidate memories while idle. It runs locally via Ollama.

1. Download from [ollama.ai](https://ollama.ai) and install it.
2. Open a terminal and run:
   ```
   ollama pull llama3.1:8b
   ```
   This downloads the AI model (~5 GB) that dreams use. Wait for it to finish.

Ollama is optional — Synapse runs without it, but dream cycles won't work.

### 4. Qdrant (for vector search)

Qdrant handles semantic memory search. It runs as a native binary — no Docker needed.

**Windows:** Download the latest `qdrant-x86_64-pc-windows-msvc.zip` from [github.com/qdrant/qdrant/releases](https://github.com/qdrant/qdrant/releases), extract it, and place `qdrant.exe` in a folder of your choice. The Windows installer will register it as an NSSM service.

**Mac (Apple Silicon):** Download `qdrant-aarch64-apple-darwin.tar.gz` from the same releases page, or install via Homebrew: `brew install qdrant`.

**Mac (Intel):** Download `qdrant-x86_64-apple-darwin.tar.gz`.

Before starting Qdrant, create `config/config.yaml` next to the binary:
```yaml
service:
  host: 127.0.0.1
```
This binds Qdrant to localhost only — do not leave it on the default `0.0.0.0`.

Qdrant is also optional — Synapse runs without it, but semantic search will not work.

### 5. OpenClaw (recommended)

OpenClaw is the Claude Code gateway that Synapse skills plug into. If you're installing Synapse to use with OpenClaw, make sure OpenClaw is already set up and running before you proceed.

---

## Installation

### Windows

1. Extract this folder somewhere (e.g. `C:\Downloads\synapse-installer\`)
2. Double-click **`install.bat`**
3. When prompted, press Enter to accept the default install location (`C:\Users\YourName\Synapse`), or type a different path
4. The installer will copy files, install dependencies, and set up autostart
5. When it finishes, look for **"Open Synapse Viewer"** on your Desktop

### Mac / Linux

1. Open Terminal and navigate to this folder:
   ```bash
   cd /path/to/synapse-installer
   ```
2. Make the script executable and run it:
   ```bash
   chmod +x install.sh
   ./install.sh
   ```
3. Press Enter to accept the default install location (`~/Synapse`), or type a different path
4. When it finishes, a launcher script will be on your Desktop (or in your home folder)

---

## After installation — first-time setup

### Step 1 — Add your API key

Open the file `[your workspace]/helix-api/.env` in any text editor (e.g. Notepad on Windows, TextEdit on Mac).

Find this line:

```
ANTHROPIC_API_KEY=your_api_key_here
```

Replace `your_api_key_here` with the key you copied from the Anthropic console. Save the file.

### Step 2 — Personalise your AI

Open these two files in your workspace and edit them:

- **`SOUL.md`** — the values and personality of your AI companion. Change these to shape how it thinks and behaves.
- **`IDENTITY.md`** — its name, current mission, and who it works with. Update this whenever your focus changes.

### Step 3 — Open the viewer

Double-click **"Open Synapse Viewer"** on your Desktop (Windows) or run the `open-synapse.sh` launcher (Mac/Linux).

Your browser will open to **http://127.0.0.1:8899** — the live Synapse dashboard.

---

## What the installer sets up

| What | Detail |
|---|---|
| Workspace | Your personal memory and config files, created from the blank template |
| Synapse server | Runs on port **8899** — powers the live viewer |
| Helix API | Runs on port **3737** — handles memory read/write |
| Qdrant | Runs on port **6333** — vector search (registered as NSSM service on Windows) |
| Autostart | All services start automatically when you log in — NSSM on Windows (Qdrant, Helix, SynapseViewer), launchd on Mac |
| Desktop launcher | One click to open the viewer |
| Mission Control | Full service stack started by `start_all.bat` via Task Scheduler task "Athena Mission Control" (Windows) |

---

## Ports used

| Service | Port | What it does |
|---|---|---|
| Synapse viewer | 8899 | Live dashboard, dream controls, diagnostics |
| Helix API | 3737 | Memory storage and retrieval |
| Ollama | 11434 | Local AI model for dream cycles |
| Qdrant | 6333 | Vector search for semantic memory |

If any of these conflict with software you already have running, you'll need to change them. See the Troubleshooting section below.

---

## Troubleshooting

### "Python not found" during install

Python isn't on your system PATH. Either reinstall Python and tick **"Add Python to PATH"** during setup, or add it manually:

- **Windows**: Search for "Environment Variables" in Start, open it, find `Path` under System Variables, and add your Python folder (e.g. `C:\Python312\` and `C:\Python312\Scripts\`).
- **Mac/Linux**: Add `export PATH="/usr/local/bin:$PATH"` to your `~/.zshrc` or `~/.bashrc`.

### The viewer opens but shows no memories

Helix API isn't running. Check:

1. Open a terminal and run: `curl http://127.0.0.1:3737/health`
2. If that fails, start Helix manually:
   - **Windows**: `cd [workspace]\helix-api` then `python -m uvicorn main:app --host 127.0.0.1 --port 3737`
   - **Mac/Linux**: same command with `python3`
3. Check `[workspace]\logs\helix-api.log` for error messages.

Most common cause: missing or incorrect `ANTHROPIC_API_KEY` in `helix-api/.env`.

### Dream cycles complete instantly with no output

Ollama isn't running or the model isn't downloaded. Check:

1. Open a terminal and run: `ollama list`
2. If `llama3.1:8b` isn't listed, run: `ollama pull llama3.1:8b`
3. If Ollama itself isn't found, reinstall it from [ollama.ai](https://ollama.ai)

### "Port already in use" error

Something else is already listening on port 8899 or 3737.

- **Windows**: Find what's using it: `netstat -ano | findstr :8899` — note the PID at the right, then `taskkill /PID [PID] /F`
- **Mac/Linux**: `lsof -i :8899` — note the PID, then `kill [PID]`

### Services don't start automatically on login (Windows)

The Scheduled Task may not have been created if the installer wasn't run as Administrator. Fix it:

1. Right-click `install.bat` → **Run as administrator**
2. Or manually open Task Scheduler → Create Task → set trigger to "At log on" → action: run `[workspace]\start-synapse.bat`

### Services don't start automatically on login (Mac)

The launchd agent may not have loaded. Run:

```bash
launchctl load -w ~/Library/LaunchAgents/com.synapse.autostart.plist
```

### Viewer shows "diagnostics: RED" for a service

Click **Diagnostics** in the viewer — it shows which services are down and on which port. Start the missing service manually (see the manual start commands below), then refresh.

---

## Manual start (if autostart fails)

If the Desktop launcher doesn't work, you can start everything from the terminal:

**Windows** — run `[workspace]\start-synapse.bat`

**Mac/Linux** — run `[workspace]/start-synapse.sh`

Or individually:

```bash
# Helix API
cd [workspace]/helix-api
python -m uvicorn main:app --host 127.0.0.1 --port 3737

# Synapse server (open a second terminal)
cd [workspace]
python -m uvicorn synapse_server:app --host 127.0.0.1 --port 8899
```

Then open **http://127.0.0.1:8899** in your browser.

---

## Uninstall

Uninstaller scripts handle everything automatically.

### Windows

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\windows\uninstall.ps1
```

Options:
- `-KeepMemory` — deletes all Synapse files except `memory/` and identity files (`SOUL.md`, `IDENTITY.md`, etc.)
- `-Force` — skips the confirmation prompt
- `-WorkspacePath C:\custom\path` — override the default workspace path

What the uninstaller removes:
- NSSM services: Qdrant, Helix, SynapseViewer
- Scheduled tasks: Athena Mission Control, SynapseAutostart
- Desktop launcher
- The workspace folder (or just the non-memory files if `-KeepMemory`)

### macOS

```bash
chmod +x mac/uninstall.sh
./mac/uninstall.sh
```

Options:
- `--keep-memory` — preserves `memory/` and identity files
- `--force` — skips confirmation
- `--workspace /path/to/Synapse` — override default path

What the uninstaller removes:
- launchd agents (`~/Library/LaunchAgents/com.synapse.*`)
- Launcher scripts on Desktop / home
- The workspace folder

Python packages installed by pip are **not** removed by either uninstaller. To clean those up:
```bash
pip uninstall -r requirements.txt -y
pip uninstall -r helix-api/requirements.txt -y
```

---

## Package contents

| Item | Purpose |
|---|---|
| `synapse/` | Synapse server, viewer, and all 16 skill modules |
| `helix-api/` | Helix memory API (FastAPI, multi-provider LLM) |
| `workspace-template/` | Blank workspace — memory structure, identity files, config templates |
| `requirements.txt` | Python packages for Synapse |
| `install.bat` | Windows one-click installer |
| `install.sh` | Mac/Linux one-click installer |
| `windows/uninstall.ps1` | Windows uninstaller |
| `mac/uninstall.sh` | macOS uninstaller |
| `docs/architecture.md` | System design, data flow diagrams, three-tier memory |
| `docs/components.md` | Every skill, service, and file explained |
| `docs/fault-codes.md` | Error codes and fixes (SYN, HLX, QDR, DRM, SVC, MAC series) |
| `README.md` | This document |

## Included skills (16)

| Skill | Purpose |
|---|---|
| atlas | System map and orientation |
| brainstem | Service orchestration with boot tiers |
| cerebellum-v300 | Procedural memory and motor control |
| compaction | Active session context compression |
| dreaming | Deep Sleep + REM cognitive maintenance |
| helix-memory | Three-tier memory read/write protocol |
| hippocampus | Memory consolidation (tactical → semantic) |
| price-it | Comparable pricing research for resale/marketplace |
| proactive-agent | WAL Protocol, autonomous goal pursuit |
| spinal-nerves | Continuous fault detection and repair |
| thalamus-v200 | Central sensory relay and memory routing |
| voice-mode | Voice output behavioural layer |
| voice-pipeline | edge-TTS → Telegram audio implementation |
| website-design-7-stage | 7-stage design and engineering methodology |
| migration | Neo4j → Helix migration tooling (archived, complete) |
| daily-logs | Daily log entry program |
