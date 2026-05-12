# Synapse + Helix — Windows Uninstaller
# Run as Administrator in PowerShell:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\windows\uninstall.ps1

param(
    [string]$WorkspacePath = "",
    [switch]$KeepMemory,
    [switch]$Force
)

$ErrorActionPreference = "Continue"

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  SYNAPSE + HELIX  |  Windows Uninstaller  " -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# ---- Resolve workspace path ----
if (-not $WorkspacePath) {
    $default = "$env:USERPROFILE\Synapse"
    $WorkspacePath = Read-Host "Workspace path to remove? [Enter for $default]"
    if (-not $WorkspacePath) { $WorkspacePath = $default }
}

if (-not (Test-Path $WorkspacePath)) {
    Write-Host "[WARN] Workspace not found at $WorkspacePath — nothing to remove." -ForegroundColor Yellow
    Write-Host "       Check the path and try again, or remove manually."
    exit 0
}

Write-Host "Workspace : $WorkspacePath"
Write-Host ""

# ---- Confirm ----
if (-not $Force) {
    if ($KeepMemory) {
        Write-Host "[INFO] --KeepMemory set: memory/ and identity files will NOT be deleted." -ForegroundColor Yellow
    } else {
        Write-Host "[WARN] This will DELETE the entire workspace including all memories." -ForegroundColor Red
        Write-Host "       Use -KeepMemory to preserve your memory/ folder and identity files." -ForegroundColor Yellow
    }
    Write-Host ""
    $confirm = Read-Host "Type YES to continue"
    if ($confirm -ne "YES") {
        Write-Host "Cancelled."
        exit 0
    }
}

# ---- Stop and remove NSSM services ----
Write-Host ""
Write-Host "Stopping and removing NSSM services..." -ForegroundColor Cyan

foreach ($svc in @("Qdrant", "Helix", "SynapseViewer")) {
    $status = & nssm status $svc 2>$null
    if ($LASTEXITCODE -eq 0) {
        & nssm stop $svc confirm 2>$null | Out-Null
        & nssm remove $svc confirm 2>$null | Out-Null
        Write-Host "  [OK] Removed NSSM service: $svc" -ForegroundColor Green
    } else {
        Write-Host "  [SKIP] NSSM service not found: $svc" -ForegroundColor Gray
    }
}

# ---- Remove Scheduled Tasks ----
Write-Host ""
Write-Host "Removing scheduled tasks..." -ForegroundColor Cyan

foreach ($task in @("Athena Mission Control", "SynapseAutostart")) {
    $existing = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
        Write-Host "  [OK] Removed scheduled task: $task" -ForegroundColor Green
    } else {
        Write-Host "  [SKIP] Scheduled task not found: $task" -ForegroundColor Gray
    }
}

# ---- Kill any running Synapse/Helix processes ----
Write-Host ""
Write-Host "Stopping any running Synapse processes..." -ForegroundColor Cyan

$ports = @(3737, 8899, 6333)
foreach ($port in $ports) {
    $pids = (netstat -ano | Select-String ":$port\s+.*LISTENING" | ForEach-Object {
        ($_ -split '\s+')[-1]
    } | Select-Object -Unique)
    foreach ($pid in $pids) {
        if ($pid -match '^\d+$') {
            Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
            Write-Host "  [OK] Killed PID $pid (was on port $port)" -ForegroundColor Green
        }
    }
}

# ---- Remove Desktop launcher ----
Write-Host ""
Write-Host "Removing Desktop launcher..." -ForegroundColor Cyan

$launcher = "$env:USERPROFILE\Desktop\Open Synapse Viewer.bat"
if (Test-Path $launcher) {
    Remove-Item $launcher -Force
    Write-Host "  [OK] Removed: $launcher" -ForegroundColor Green
} else {
    Write-Host "  [SKIP] Launcher not found on Desktop." -ForegroundColor Gray
}

# ---- Remove launchd plist (if Mac files were copied here somehow) ----
# N/A on Windows — only relevant on Mac

# ---- Remove or preserve workspace ----
Write-Host ""
Write-Host "Removing workspace files..." -ForegroundColor Cyan

if ($KeepMemory) {
    # Delete everything except memory/ and identity files
    $keep = @("memory", "SOUL.md", "IDENTITY.md", "MEMORY.md", "LESSONS.md",
              "INFRA.md", "AGENTS.md", "USER.md", "ASES.md", "heartbeat.json",
              "dreams", "ases")

    Get-ChildItem -Path $WorkspacePath -Force | Where-Object {
        $_.Name -notin $keep
    } | ForEach-Object {
        Remove-Item $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "  [OK] Removed: $($_.Name)" -ForegroundColor Green
    }

    Write-Host ""
    Write-Host "  [KEPT] memory/ folder and identity files preserved at:" -ForegroundColor Yellow
    Write-Host "         $WorkspacePath" -ForegroundColor Yellow
    Write-Host "  Back them up before deleting the folder manually." -ForegroundColor Yellow

} else {
    Remove-Item $WorkspacePath -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $WorkspacePath) {
        Write-Host "  [WARN] Some files could not be deleted (deep paths or locks)." -ForegroundColor Yellow
        Write-Host "         Delete $WorkspacePath manually." -ForegroundColor Yellow
    } else {
        Write-Host "  [OK] Workspace deleted: $WorkspacePath" -ForegroundColor Green
    }
}

# ---- Done ----
Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Uninstall complete."
Write-Host ""
Write-Host "  Removed:"
Write-Host "    - NSSM services (Qdrant, Helix, SynapseViewer)"
Write-Host "    - Scheduled tasks (Athena Mission Control, SynapseAutostart)"
Write-Host "    - Desktop launcher"
if (-not $KeepMemory) {
    Write-Host "    - Workspace: $WorkspacePath"
} else {
    Write-Host "    - Workspace files (memory/ preserved)"
}
Write-Host ""
Write-Host "  Python packages installed by pip are NOT removed."
Write-Host "  To remove them: pip uninstall -r requirements.txt -y"
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
