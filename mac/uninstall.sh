#!/usr/bin/env bash
# Synapse + Helix — macOS Uninstaller
# Usage:
#   chmod +x mac/uninstall.sh
#   ./mac/uninstall.sh [--keep-memory] [--force] [--workspace /path/to/Synapse]

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

ok()   { echo -e "${GREEN}[OK]${NC} $*"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
skip() { echo -e "\033[0;37m[SKIP]${NC} $*"; }
info() { echo -e "${CYAN}[INFO]${NC} $*"; }

KEEP_MEMORY=false
FORCE=false
WORKSPACE=""

# ---- Parse args ----
while [[ $# -gt 0 ]]; do
    case "$1" in
        --keep-memory) KEEP_MEMORY=true; shift ;;
        --force)       FORCE=true; shift ;;
        --workspace)   WORKSPACE="$2"; shift 2 ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

echo
echo -e "${BOLD}${CYAN}============================================${NC}"
echo -e "${BOLD}${CYAN}  SYNAPSE + HELIX  |  macOS Uninstaller    ${NC}"
echo -e "${BOLD}${CYAN}============================================${NC}"
echo

# ---- Resolve workspace ----
if [[ -z "$WORKSPACE" ]]; then
    DEFAULT_WS="$HOME/Synapse"
    read -rp "Workspace path to remove? [Enter for $DEFAULT_WS] " WORKSPACE
    WORKSPACE="${WORKSPACE:-$DEFAULT_WS}"
    WORKSPACE="${WORKSPACE/#\~/$HOME}"
fi

if [[ ! -d "$WORKSPACE" ]]; then
    warn "Workspace not found at $WORKSPACE — nothing to remove."
    warn "Check the path and try again, or remove manually."
    exit 0
fi

info "Workspace: $WORKSPACE"
echo

# ---- Confirm ----
if [[ "$FORCE" != "true" ]]; then
    if [[ "$KEEP_MEMORY" == "true" ]]; then
        warn "--keep-memory set: memory/ and identity files will NOT be deleted."
    else
        echo -e "${RED}[WARN]${NC} This will DELETE the entire workspace including all memories."
        warn "Use --keep-memory to preserve your memory/ folder and identity files."
    fi
    echo
    read -rp "Type YES to continue: " confirm
    if [[ "$confirm" != "YES" ]]; then
        echo "Cancelled."
        exit 0
    fi
fi

# ---- Unload launchd agents ----
echo
info "Unloading launchd agents..."

PLIST_DIR="$HOME/Library/LaunchAgents"

for label in "com.synapse.autostart" "com.synapse.qdrant" "com.synapse.helix" "com.synapse.viewer"; do
    PLIST="$PLIST_DIR/$label.plist"
    if [[ -f "$PLIST" ]]; then
        launchctl unload "$PLIST" 2>/dev/null || true
        rm -f "$PLIST"
        ok "Removed launchd agent: $label"
    else
        skip "launchd agent not found: $label"
    fi
done

# ---- Kill any running processes on Synapse ports ----
echo
info "Stopping any running Synapse processes..."

for port in 3737 8899 6333; do
    pid=$(lsof -ti ":$port" 2>/dev/null || true)
    if [[ -n "$pid" ]]; then
        kill -9 $pid 2>/dev/null || true
        ok "Killed PID $pid (was on port $port)"
    fi
done

# Also kill by process name
for name in "synapse_server" "uvicorn main:app" "qdrant"; do
    pkill -f "$name" 2>/dev/null || true
done

# ---- Remove Desktop / home launcher ----
echo
info "Removing launcher..."

for loc in "$HOME/Desktop/open-synapse.sh" "$HOME/open-synapse.sh"; do
    if [[ -f "$loc" ]]; then
        rm -f "$loc"
        ok "Removed: $loc"
    fi
done

# ---- Remove or preserve workspace ----
echo
info "Removing workspace..."

if [[ "$KEEP_MEMORY" == "true" ]]; then
    # Keep memory/ and identity files
    KEEP_LIST=("memory" "SOUL.md" "IDENTITY.md" "MEMORY.md" "LESSONS.md"
               "INFRA.md" "AGENTS.md" "USER.md" "ASES.md" "heartbeat.json"
               "dreams" "ases")

    for item in "$WORKSPACE"/*/  "$WORKSPACE"/*; do
        name=$(basename "$item")
        keep=false
        for k in "${KEEP_LIST[@]}"; do
            if [[ "$name" == "$k" ]]; then keep=true; break; fi
        done
        if [[ "$keep" == "false" ]] && [[ -e "$item" ]]; then
            rm -rf "$item"
            ok "Removed: $name"
        fi
    done

    echo
    warn "memory/ folder and identity files preserved at:"
    warn "  $WORKSPACE"
    warn "Back them up before deleting the folder manually."

else
    rm -rf "$WORKSPACE"
    ok "Workspace deleted: $WORKSPACE"
fi

# ---- Done ----
echo
echo -e "${BOLD}${CYAN}============================================${NC}"
echo -e "${BOLD}Uninstall complete.${NC}"
echo
echo "  Removed:"
echo "    - launchd agents (com.synapse.*)"
echo "    - Launcher scripts"
if [[ "$KEEP_MEMORY" == "true" ]]; then
    echo "    - Workspace files (memory/ preserved)"
else
    echo "    - Workspace: $WORKSPACE"
fi
echo
echo "  Python packages installed by pip are NOT removed."
echo "  To remove them:"
echo "    pip3 uninstall -r requirements.txt -y"
echo "    pip3 uninstall -r helix-api/requirements.txt -y"
echo -e "${BOLD}${CYAN}============================================${NC}"
echo
