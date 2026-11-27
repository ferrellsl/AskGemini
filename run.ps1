# Starts AskGemini (Alexa skill backend) on 127.0.0.1:5001. Run by the AskGemini scheduled task.
$base = $PSScriptRoot
foreach ($line in Get-Content "$base\askgemini.env") {
    if ($line -match '^\s*([A-Z_]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim(), 'Process') }
}
$log = "$base\askgemini.log"
if ((Test-Path $log) -and (Get-Item $log).Length -gt 10MB) { Move-Item $log "$log.old" -Force }
Set-Location "$base\skill"
& "$base\venv\Scripts\python.exe" -u app.py *>> $log
