# Registers (or updates) current-user logon tasks in Windows Task Scheduler:
# the Telegram bot and the knowledge-base watch indexer.
# Run: powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
# NOTE: ASCII-only on purpose — PowerShell 5.1 misreads BOM-less UTF-8 scripts as ANSI.

$root = Split-Path -Parent $PSScriptRoot
$wrapper = Join-Path $root "scripts\run-service.ps1"

$services = @(
    @{ Name = "TradingAgent-Bot";     Module = "services.tg_bot";       Log = "bot" },
    @{ Name = "TradingAgent-KBWatch"; Module = "services.kb.cli watch"; Log = "kb-watch" },
    @{ Name = "TradingAgent-Alerts";  Module = "services.alerts";       Log = "alerts" },
    @{ Name = "TradingAgent-Jarvis";  Module = "services.control.voice_operator"; Log = "jarvis" }
)

foreach ($svc in $services) {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument (
        "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$wrapper`" " +
        "-Module `"$($svc.Module)`" -LogName $($svc.Log)"
    )
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit (New-TimeSpan -Days 3650)
    Register-ScheduledTask -TaskName $svc.Name -Action $action -Trigger $trigger `
        -Settings $settings -Force | Out-Null
    Write-Host "Registered: $($svc.Name)"
}
Write-Host "Done. Start now with: schtasks /run /tn TradingAgent-Bot (and TradingAgent-KBWatch)"
