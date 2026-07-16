# Autostart wrapper: keeps a service alive (restart on crash) with a rotating log.
# Usage: powershell -File run-service.ps1 -Module services.tg_bot -LogName bot
# NOTE: ASCII-only on purpose — PowerShell 5.1 misreads BOM-less UTF-8 scripts as ANSI.
param(
    [Parameter(Mandatory = $true)][string]$Module,
    [Parameter(Mandatory = $true)][string]$LogName
)

$root = Split-Path -Parent $PSScriptRoot   # D:\AI AGENT
$python = Join-Path $root ".venv\Scripts\python.exe"
$logDir = Join-Path $root "data\logs"
$log = Join-Path $logDir "$LogName.log"
$maxBytes = 5MB

New-Item -ItemType Directory -Force $logDir | Out-Null
Set-Location $root
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"

while ($true) {
    if ((Test-Path $log) -and (Get-Item $log).Length -gt $maxBytes) {
        Move-Item -Force $log "$log.old"
    }
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Encoding utf8 $log "[$ts] === start $Module ==="
    # cmd redirect: python writes raw UTF-8 (PowerShell redirect would produce UTF-16)
    & cmd /c "`"$python`" -m $Module >> `"$log`" 2>&1"
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Encoding utf8 $log "[$ts] === $Module exited (code $LASTEXITCODE), restart in 15s ==="
    Start-Sleep -Seconds 15
}
