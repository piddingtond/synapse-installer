#!/usr/bin/env python3
"""
Helix — Interactive Setup Menu
Run:  python setup_menu.py
"""

from __future__ import annotations
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

# ── Dependency guard ──────────────────────────────────────────────────────────
missing = []
try:
    import questionary
    from questionary import Style
except ImportError:
    missing.append("questionary")
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich import box
except ImportError:
    missing.append("rich")

if missing:
    print(f"Missing packages: {', '.join(missing)}")
    print("Run:  pip install questionary rich")
    sys.exit(1)

# ── Constants ─────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent
ENV_FILE     = PROJECT_ROOT / ".env"
PID_FILE     = PROJECT_ROOT / ".server.pid"
SERVER_URL   = "http://127.0.0.1:3737"

console = Console()

# ── Custom questionary style ──────────────────────────────────────────────────
MENU_STYLE = Style([
    ("qmark",        "fg:#00d7ff bold"),
    ("question",     "fg:#ffffff bold"),
    ("answer",       "fg:#00d7ff bold"),
    ("pointer",      "fg:#00d7ff bold"),
    ("highlighted",  "fg:#00d7ff bold"),
    ("selected",     "fg:#00ff87"),
    ("separator",    "fg:#444444"),
    ("instruction",  "fg:#888888"),
    ("text",         "fg:#cccccc"),
    ("disabled",     "fg:#555555 italic"),
])

# ── Provider catalogue ────────────────────────────────────────────────────────
PROVIDERS = {
    "anthropic":   {"label": "Anthropic (Claude)",  "env": "ANTHROPIC_API_KEY",  "prefix": "sk-ant-", "url": "https://console.anthropic.com/"},
    "openai":      {"label": "OpenAI (GPT / o-series)","env": "OPENAI_API_KEY",  "prefix": "sk-",     "url": "https://platform.openai.com/api-keys"},
    "google":      {"label": "Google (Gemini)",      "env": "GOOGLE_API_KEY",     "prefix": "AI",      "url": "https://aistudio.google.com/app/apikey"},
    "mistral":     {"label": "Mistral AI",           "env": "MISTRAL_API_KEY",    "prefix": "",        "url": "https://console.mistral.ai/"},
    "groq":        {"label": "Groq (ultra-fast)",    "env": "GROQ_API_KEY",       "prefix": "gsk_",    "url": "https://console.groq.com/keys"},
    "xai":         {"label": "xAI (Grok)",           "env": "XAI_API_KEY",        "prefix": "xai-",    "url": "https://x.ai/api"},
    "cohere":      {"label": "Cohere",               "env": "COHERE_API_KEY",     "prefix": "",        "url": "https://dashboard.cohere.com/api-keys"},
    "together_ai": {"label": "Together AI",          "env": "TOGETHER_API_KEY",   "prefix": "",        "url": "https://api.together.xyz/settings/api-keys"},
    "fireworks_ai":{"label": "Fireworks AI",         "env": "FIREWORKS_API_KEY",  "prefix": "fw_",     "url": "https://fireworks.ai/account/api-keys"},
}

# Model groups (subset for display — full list in config.py)
MODEL_GROUPS = {
    "anthropic": [
        ("claude-sonnet-4-6",           "Claude Sonnet 4.6   ★ recommended",  "standard", "200k"),
        ("claude-opus-4-6",             "Claude Opus 4.6     most capable",   "premium",  "200k"),
        ("claude-haiku-4-5-20251001",   "Claude Haiku 4.5    fastest/cheap",  "fast",     "200k"),
        ("claude-3-5-sonnet-20241022",  "Claude 3.5 Sonnet   prev-gen",       "standard", "200k"),
    ],
    "openai": [
        ("openai/gpt-4o",      "GPT-4o        flagship",       "standard", "128k"),
        ("openai/gpt-4o-mini", "GPT-4o Mini   fast+cheap",     "fast",     "128k"),
        ("openai/o3",          "o3            reasoning",       "premium",  "200k"),
        ("openai/o4-mini",     "o4 Mini       fast reasoning",  "standard", "200k"),
    ],
    "google": [
        ("gemini/gemini-2.5-pro-preview-03-25", "Gemini 2.5 Pro    top-tier",   "premium",  "1M"),
        ("gemini/gemini-2.0-flash",             "Gemini 2.0 Flash  fast",       "fast",     "1M"),
        ("gemini/gemini-1.5-pro",               "Gemini 1.5 Pro    prev-gen",   "standard", "1M"),
    ],
    "mistral": [
        ("mistral/mistral-large-latest", "Mistral Large   flagship",     "premium",  "128k"),
        ("mistral/mistral-small-latest", "Mistral Small   fast",         "fast",     "32k"),
        ("mistral/codestral-latest",     "Codestral       code-expert",  "standard", "32k"),
    ],
    "groq": [
        ("groq/llama-3.3-70b-versatile", "Llama 3.3 70B  ultra-fast",   "standard", "128k"),
        ("groq/llama3-8b-8192",          "Llama 3 8B     super-fast",   "fast",     "8k"),
        ("groq/gemma2-9b-it",            "Gemma 2 9B     fast",         "fast",     "8k"),
        ("groq/mixtral-8x7b-32768",      "Mixtral 8x7B   fast MoE",     "standard", "32k"),
    ],
    "xai": [
        ("xai/grok-3",      "Grok 3       flagship",  "premium",  "131k"),
        ("xai/grok-3-mini", "Grok 3 Mini  fast",      "standard", "131k"),
    ],
    "cohere": [
        ("cohere/command-r-plus-08-2024", "Command R+  RAG-optimised", "premium",  "128k"),
        ("cohere/command-r-08-2024",      "Command R   fast",          "standard", "128k"),
    ],
    "ollama (local)": [
        ("ollama/llama3.2",       "Llama 3.2 3B    small/fast",    "local", "128k"),
        ("ollama/llama3.2:1b",    "Llama 3.2 1B    tiny",          "local", "128k"),
        ("ollama/mistral",        "Mistral 7B",                     "local", "32k"),
        ("ollama/qwen2.5",        "Qwen 2.5 7B",                   "local", "128k"),
        ("ollama/qwen2.5-coder",  "Qwen 2.5 Coder  code-expert",   "local", "128k"),
        ("ollama/phi4",           "Phi-4           reasoning",      "local", "16k"),
        ("ollama/deepseek-r1",    "DeepSeek R1     reasoning",      "local", "64k"),
        ("ollama/codellama",      "Code Llama",                     "local", "16k"),
        ("ollama/gemma2",         "Gemma 2 9B",                     "local", "8k"),
    ],
    "lm_studio (local)": [
        ("lm_studio/local", "Any model loaded in LM Studio", "local", "varies"),
    ],
}

# ── .env helpers ──────────────────────────────────────────────────────────────

def read_env() -> dict:
    """Read .env into a dict."""
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def write_env(env: dict) -> None:
    """Write dict back to .env, preserving comments and ordering."""
    existing_lines = []
    if ENV_FILE.exists():
        existing_lines = ENV_FILE.read_text().splitlines()

    # Update or append each key
    updated_keys = set()
    new_lines = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=")[0].strip()
            if k in env:
                new_lines.append(f"{k}={env[k]}")
                updated_keys.add(k)
                continue
        new_lines.append(line)

    # Append new keys not already in file
    for k, v in env.items():
        if k not in updated_keys:
            new_lines.append(f"{k}={v}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n")


def get_env_val(key: str, default: str = "") -> str:
    return read_env().get(key, os.environ.get(key, default))


# ── Banner ────────────────────────────────────────────────────────────────────

def show_banner():
    console.clear()
    console.print(Panel(
        Text.from_markup(
            "[bold cyan]Helix API[/bold cyan]\n"
            "[dim]Multi-provider LLM · Vault · Agent[/dim]"
        ),
        border_style="cyan",
        padding=(1, 4),
        subtitle="[dim]Setup & Configuration[/dim]",
        subtitle_align="right",
    ))


# ── Status bar ────────────────────────────────────────────────────────────────

def show_status_bar():
    env  = read_env()
    model = env.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")

    # Check which providers have keys
    configured = [p for p, info in PROVIDERS.items() if env.get(info["env"])]
    provider_str = ", ".join(configured) if configured else "[red]none[/red]"

    # Server running?
    server_status = _server_status_text()

    console.print(
        f"  [dim]Model:[/dim] [cyan]{model}[/cyan]  "
        f"[dim]Providers:[/dim] [green]{provider_str}[/green]  "
        f"[dim]Server:[/dim] {server_status}",
        highlight=False,
    )
    console.print()


def _server_status_text() -> str:
    try:
        import urllib.request
        with urllib.request.urlopen(f"{SERVER_URL}/health", timeout=1) as r:
            return "[green]● running[/green]"
    except Exception:
        return "[red]○ stopped[/red]"


# ── Main menu ─────────────────────────────────────────────────────────────────

MAIN_CHOICES = [
    questionary.Choice("🔑  API Keys          — add or update provider keys",   value="keys"),
    questionary.Choice("🤖  Default Model     — pick from all providers",       value="model"),
    questionary.Choice("📁  Vault & Paths     — set storage locations",         value="paths"),
    questionary.Choice("🔗  Tools & Local LLMs — Ollama · LM Studio · MCP",   value="tools"),
    questionary.Choice("🚀  Server Control    — start · stop · status · logs", value="server"),
    questionary.Choice("🧪  Run Tests         — full test suite",               value="tests"),
    questionary.Choice("📋  View Config       — show current .env settings",   value="config"),
    questionary.Separator(),
    questionary.Choice("❌  Exit",                                              value="exit"),
]


def main_menu():
    show_banner()
    show_status_bar()
    choice = questionary.select(
        "What would you like to do?",
        choices=MAIN_CHOICES,
        style=MENU_STYLE,
    ).ask()
    return choice


# ── API Keys menu ─────────────────────────────────────────────────────────────

def menu_api_keys():
    while True:
        show_banner()
        console.print(Panel("[bold]API Keys[/bold] — configure provider credentials", border_style="cyan", padding=(0, 2)))
        console.print()

        env = read_env()

        # Build choices showing current key status
        choices = []
        for pid, info in PROVIDERS.items():
            current = env.get(info["env"], "")
            if current:
                masked  = current[:8] + "****" + current[-4:] if len(current) > 12 else "****"
                status  = f"[green]✓[/green] {masked}"
            else:
                status  = "[red]✗ not set[/red]"
            choices.append(questionary.Choice(
                f"{info['label']:<28} {status}",
                value=pid,
            ))
        choices.append(questionary.Separator())
        choices.append(questionary.Choice("← Back to main menu", value="back"))

        provider_id = questionary.select(
            "Select a provider to configure:",
            choices=choices,
            style=MENU_STYLE,
        ).ask()

        if provider_id in (None, "back"):
            return

        info = PROVIDERS[provider_id]
        console.print(f"\n  [dim]Get your key at:[/dim] [link={info['url']}]{info['url']}[/link]")
        console.print()

        key = questionary.password(
            f"Paste your {info['label']} API key (Enter to skip):",
            style=MENU_STYLE,
        ).ask()

        if key and key.strip():
            key = key.strip()
            write_env({info["env"]: key})
            console.print(f"  [green]✓ Saved[/green] {info['env']}")
            time.sleep(0.8)


# ── Model picker ──────────────────────────────────────────────────────────────

def menu_model_picker():
    show_banner()
    console.print(Panel("[bold]Default Model[/bold] — choose which model the API uses by default", border_style="cyan", padding=(0, 2)))
    console.print()

    current = get_env_val("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    console.print(f"  [dim]Current default:[/dim] [cyan]{current}[/cyan]\n")

    # Provider picker first
    provider_choices = [
        questionary.Choice(f"{group.upper():<20}", value=group)
        for group in MODEL_GROUPS
    ]
    provider_choices.append(questionary.Separator())
    provider_choices.append(questionary.Choice("← Back", value="back"))

    group = questionary.select(
        "Select provider group:",
        choices=provider_choices,
        style=MENU_STYLE,
    ).ask()

    if group in (None, "back"):
        return

    models = MODEL_GROUPS[group]
    model_choices = []
    for mid, label, tier, ctx in models:
        tier_color = {"premium": "magenta", "standard": "cyan", "fast": "green", "local": "yellow"}.get(tier, "white")
        display = f"{label:<42} [{tier_color}]{tier:<8}[/{tier_color}]  {ctx}"
        marker  = " ◀ current" if mid == current else ""
        model_choices.append(questionary.Choice(display + marker, value=mid))
    model_choices.append(questionary.Separator())
    model_choices.append(questionary.Choice("← Back", value="back"))

    chosen = questionary.select(
        "Select default model:",
        choices=model_choices,
        style=MENU_STYLE,
    ).ask()

    if chosen and chosen != "back":
        write_env({"ANTHROPIC_MODEL": chosen})
        console.print(f"\n  [green]✓ Default model set to:[/green] [cyan]{chosen}[/cyan]")
        console.print("  [dim]Restart the server for this to take effect.[/dim]")
        time.sleep(1.5)

# ── Vault & Paths menu ────────────────────────────────────────────────────────

def menu_paths():
    while True:
        show_banner()
        console.print(Panel("[bold]Vault & Paths[/bold] — set storage locations", border_style="cyan", padding=(0, 2)))
        console.print()
        env = read_env()

        PATH_KEYS = [
            ("VAULT_PATH",  "Vault (Markdown notes)",  "./vault"),
            ("UPLOAD_PATH", "Uploads folder",          "./uploads"),
            ("WATCH_PATH",  "Watch folder (auto-ingest)", "./watch"),
            ("DATA_DIR",    "Agent data / memory",     "./data"),
            ("LOG_DIR",     "Logs",                    "./logs"),
        ]

        choices = []
        for key, label, default in PATH_KEYS:
            val = env.get(key, default)
            choices.append(questionary.Choice(f"{label:<30}  [dim]{val}[/dim]", value=key))
        choices.append(questionary.Separator())
        choices.append(questionary.Choice("← Back", value="back"))

        selected = questionary.select(
            "Select a path to change:",
            choices=choices,
            style=MENU_STYLE,
        ).ask()

        if selected in (None, "back"):
            return

        label = next(l for k, l, _ in PATH_KEYS if k == selected)
        current_val = env.get(selected, "")
        new_val = questionary.text(
            f"Enter path for {label} (current: {current_val or 'not set'}):",
            default=current_val,
            style=MENU_STYLE,
        ).ask()

        if new_val is not None and new_val.strip():
            write_env({selected: new_val.strip()})
            console.print(f"  [green]✓ Saved[/green] {selected}={new_val.strip()}")
            time.sleep(0.6)


# ── Tools & Local LLMs ───────────────────────────────────────────────────────

def menu_tools():
    while True:
        show_banner()
        console.print(Panel("[bold]Tools & Local LLMs[/bold] — Ollama · LM Studio · server config", border_style="cyan", padding=(0, 2)))
        console.print()
        env = read_env()

        ollama_url   = env.get("OLLAMA_BASE_URL",   "http://localhost:11434")
        lmstudio_url = env.get("LMSTUDIO_BASE_URL", "http://localhost:1234/v1")
        port         = env.get("PORT",  "3737")
        host         = env.get("HOST",  "127.0.0.1")

        choices = [
            questionary.Choice(f"Ollama URL          [dim]{ollama_url}[/dim]",   value="ollama"),
            questionary.Choice(f"LM Studio URL       [dim]{lmstudio_url}[/dim]", value="lmstudio"),
            questionary.Choice(f"API host            [dim]{host}:{port}[/dim]",  value="server_addr"),
            questionary.Choice("Test Ollama connection",                          value="test_ollama"),
            questionary.Choice("Test LM Studio connection",                       value="test_lmstudio"),
            questionary.Separator(),
            questionary.Choice("← Back", value="back"),
        ]

        selected = questionary.select("Select option:", choices=choices, style=MENU_STYLE).ask()

        if selected in (None, "back"):
            return

        if selected == "ollama":
            val = questionary.text("Ollama base URL:", default=ollama_url, style=MENU_STYLE).ask()
            if val:
                write_env({"OLLAMA_BASE_URL": val.strip()})
                console.print("  [green]✓ Saved[/green]")
                time.sleep(0.6)

        elif selected == "lmstudio":
            val = questionary.text("LM Studio base URL:", default=lmstudio_url, style=MENU_STYLE).ask()
            if val:
                write_env({"LMSTUDIO_BASE_URL": val.strip()})
                console.print("  [green]✓ Saved[/green]")
                time.sleep(0.6)

        elif selected == "server_addr":
            h = questionary.text("Host:", default=host, style=MENU_STYLE).ask()
            p = questionary.text("Port:", default=port, style=MENU_STYLE).ask()
            if h and p:
                write_env({"HOST": h.strip(), "PORT": p.strip()})
                console.print("  [green]✓ Saved[/green]")
                time.sleep(0.6)

        elif selected == "test_ollama":
            console.print(f"  Testing [cyan]{ollama_url}[/cyan] ...")
            try:
                import urllib.request
                with urllib.request.urlopen(ollama_url, timeout=3) as r:
                    console.print("  [green]✓ Ollama is reachable[/green]")
            except Exception as e:
                console.print(f"  [red]✗ Cannot reach Ollama:[/red] {e}")
                console.print("  [dim]Start with: ollama serve[/dim]")
            input("  Press Enter to continue...")

        elif selected == "test_lmstudio":
            console.print(f"  Testing [cyan]{lmstudio_url}[/cyan] ...")
            try:
                import urllib.request
                with urllib.request.urlopen(lmstudio_url, timeout=3) as r:
                    console.print("  [green]✓ LM Studio is reachable[/green]")
            except Exception as e:
                console.print(f"  [red]✗ Cannot reach LM Studio:[/red] {e}")
                console.print("  [dim]Open LM Studio → Local Server → Start Server[/dim]")
            input("  Press Enter to continue...")


# ── Server Control ────────────────────────────────────────────────────────────

def _get_server_pid() -> Optional[int]:
    if PID_FILE.exists():
        try:
            return int(PID_FILE.read_text().strip())
        except Exception:
            pass
    return None


def _server_running() -> bool:
    pid = _get_server_pid()
    if pid:
        try:
            os.kill(pid, 0)
            return True
        except (ProcessLookupError, PermissionError):
            pass
    return False


def menu_server():
    while True:
        show_banner()
        running = _server_running()
        status  = "[green]● RUNNING[/green]" if running else "[red]○ STOPPED[/red]"
        console.print(Panel(f"[bold]Server Control[/bold]   {status}", border_style="cyan", padding=(0, 2)))
        console.print()

        choices = []
        if running:
            choices += [
                questionary.Choice("● View health status", value="health"),
                questionary.Choice("↺  Restart server",   value="restart"),
                questionary.Choice("■  Stop server",      value="stop"),
            ]
        else:
            choices.append(questionary.Choice("▶  Start server", value="start"))

        choices += [
            questionary.Choice("📜 View logs (tail)",   value="logs"),
            questionary.Separator(),
            questionary.Choice("← Back", value="back"),
        ]

        selected = questionary.select("Server action:", choices=choices, style=MENU_STYLE).ask()

        if selected in (None, "back"):
            return

        env  = read_env()
        host = env.get("HOST", "127.0.0.1")
        port = env.get("PORT", "3737")

        if selected == "start":
            console.print("  [cyan]Starting Helix API...[/cyan]")
            log_dir = Path(env.get("LOG_DIR", "./logs"))
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "api.log"
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "main:app",
                 "--host", host, "--port", port, "--log-level", "info"],
                stdout=open(log_file, "a"),
                stderr=subprocess.STDOUT,
                cwd=str(PROJECT_ROOT),
            )
            PID_FILE.write_text(str(proc.pid))
            console.print(f"  [green]✓ Server started[/green]  PID={proc.pid}")
            console.print(f"  [dim]Listening at http://{host}:{port}[/dim]")
            console.print(f"  [dim]Logs → {log_file}[/dim]")
            time.sleep(1.2)
            # Quick health check
            time.sleep(1.5)
            try:
                import urllib.request
                with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=3) as r:
                    console.print("  [green]✓ Health check passed[/green]")
            except Exception:
                console.print("  [yellow]⚠ Server may still be starting — check logs if needed[/yellow]")
            input("  Press Enter to continue...")

        elif selected == "stop":
            pid = _get_server_pid()
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                    PID_FILE.unlink(missing_ok=True)
                    console.print(f"  [green]✓ Server stopped[/green] (PID {pid})")
                except Exception as e:
                    console.print(f"  [red]Error:[/red] {e}")
            time.sleep(0.8)

        elif selected == "restart":
            pid = _get_server_pid()
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                    time.sleep(1)
                except Exception:
                    pass
            # Restart via start logic
            env  = read_env()
            host = env.get("HOST", "127.0.0.1")
            port = env.get("PORT", "3737")
            log_dir = Path(env.get("LOG_DIR", "./logs"))
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "api.log"
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "main:app",
                 "--host", host, "--port", port],
                stdout=open(log_file, "a"),
                stderr=subprocess.STDOUT,
                cwd=str(PROJECT_ROOT),
            )
            PID_FILE.write_text(str(proc.pid))
            console.print(f"  [green]✓ Restarted[/green]  PID={proc.pid}")
            time.sleep(1)

        elif selected == "health":
            console.print(f"  Checking [cyan]http://{host}:{port}/health[/cyan] ...")
            try:
                import urllib.request, json
                with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=3) as r:
                    data = json.loads(r.read())
                    t = Table(box=box.SIMPLE, show_header=False)
                    for k, v in data.items():
                        t.add_row(f"[dim]{k}[/dim]", f"[cyan]{v}[/cyan]")
                    console.print(t)
            except Exception as e:
                console.print(f"  [red]✗ {e}[/red]")
            console.print()
            console.print(f"  [dim]Docs: http://{host}:{port}/docs[/dim]")
            input("  Press Enter to continue...")

        elif selected == "logs":
            env     = read_env()
            log_dir = Path(env.get("LOG_DIR", "./logs"))
            log_file = log_dir / "api.log"
            if log_file.exists():
                console.print(f"  [dim]Showing last 30 lines of {log_file}[/dim]\n")
                lines = log_file.read_text().splitlines()[-30:]
                for line in lines:
                    console.print(f"  [dim]{line}[/dim]")
            else:
                console.print("  [dim]No log file found — start the server first.[/dim]")
            input("\n  Press Enter to continue...")


# ── Tests ─────────────────────────────────────────────────────────────────────

def menu_tests():
    show_banner()
    console.print(Panel("[bold]Run Tests[/bold] — full pytest suite", border_style="cyan", padding=(0, 2)))
    console.print()

    choices = [
        questionary.Choice("Run all tests",            value="all"),
        questionary.Choice("Health & models only",     value="health"),
        questionary.Choice("Chat tests only",          value="chat"),
        questionary.Choice("Vault tests only",         value="vault"),
        questionary.Choice("Security tests only",      value="security"),
        questionary.Choice("Multi-provider tests only",value="multi"),
        questionary.Separator(),
        questionary.Choice("← Back", value="back"),
    ]

    selected = questionary.select("Which tests?", choices=choices, style=MENU_STYLE).ask()

    file_map = {
        "all":      [],
        "health":   ["test_health.py"],
        "chat":     ["test_chat.py"],
        "vault":    ["test_vault.py", "test_vault_tools.py"],
        "security": ["test_security.py"],
        "multi":    ["test_multi_provider.py"],
    }

    if selected in (None, "back"):
        return

    files = file_map.get(selected, [])
    cmd   = [sys.executable, "-m", "pytest", "-v"] + files

    console.print(f"  [dim]Running:[/dim] [cyan]{' '.join(cmd)}[/cyan]\n")
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT))

    if result.returncode == 0:
        console.print("\n  [green]✓ All tests passed![/green]")
    else:
        console.print("\n  [red]✗ Some tests failed.[/red]")

    input("\n  Press Enter to continue...")


# ── View Config ───────────────────────────────────────────────────────────────

def menu_view_config():
    show_banner()
    console.print(Panel("[bold]Current Configuration[/bold] — from .env", border_style="cyan", padding=(0, 2)))
    console.print()

    env = read_env()
    if not env:
        console.print("  [yellow]No .env file found. Run setup to create one.[/yellow]")
        input("  Press Enter to continue...")
        return

    t = Table(box=box.SIMPLE, show_header=True, header_style="bold cyan")
    t.add_column("Setting", style="dim")
    t.add_column("Value")

    # Sensitive keys to mask
    MASK = {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY",
            "MISTRAL_API_KEY", "GROQ_API_KEY", "XAI_API_KEY",
            "COHERE_API_KEY", "TOGETHER_API_KEY", "FIREWORKS_API_KEY", "SESSION_SECRET"}

    for k, v in sorted(env.items()):
        if k in MASK and v:
            display = v[:6] + "****" + v[-3:] if len(v) > 9 else "****"
        else:
            display = v or "[dim](not set)[/dim]"
        t.add_row(k, display)

    console.print(t)
    input("\n  Press Enter to continue...")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    MENU_FN = {
        "keys":   menu_api_keys,
        "model":  menu_model_picker,
        "paths":  menu_paths,
        "tools":  menu_tools,
        "server": menu_server,
        "tests":  menu_tests,
        "config": menu_view_config,
    }

    while True:
        try:
            choice = main_menu()
        except KeyboardInterrupt:
            console.print("\n\n  [dim]Goodbye![/dim]\n")
            break

        if choice is None or choice == "exit":
            console.print("\n  [dim]Goodbye![/dim]\n")
            break

        fn = MENU_FN.get(choice)
        if fn:
            try:
                fn()
            except KeyboardInterrupt:
                pass  # Ctrl-C inside a sub-menu returns to main


if __name__ == "__main__":
    main()
