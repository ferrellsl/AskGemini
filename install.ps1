# One-time setup on Windows: creates the Python venv, a settings file, and a scheduled task that
# runs the skill backend as SYSTEM at boot (restarting it if it stops). Run from an elevated PowerShell.
#   .\install.ps1                       (uses the first "python" on PATH)
#   .\install.ps1 -Python "C:\Program Files\Python312\python.exe"
param([string]$Python = "python")
$ErrorActionPreference = 'Stop'
$base = $PSScriptRoot

if (-not (Test-Path "$base\venv\Scripts\python.exe")) {
    & $Python -m venv "$base\venv"
}
& "$base\venv\Scripts\python.exe" -m pip install -q -r "$base\requirements.txt"

if (-not (Test-Path "$base\askgemini.env")) {
    Copy-Item "$base\askgemini.env.example" "$base\askgemini.env"
    # The file will hold your API key: limit it to SYSTEM and Administrators.
    icacls "$base\askgemini.env" /inheritance:r /grant:r "SYSTEM:F" "Administrators:F" | Out-Null
    Write-Host "Created askgemini.env - put your Gemini API key in it."
}

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$base\run.ps1`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName 'AskGemini' -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description 'AskGemini Alexa skill backend on 127.0.0.1:5001' -Force | Out-Null
Write-Host "Scheduled task AskGemini registered. Start it now with: Start-ScheduledTask AskGemini"
