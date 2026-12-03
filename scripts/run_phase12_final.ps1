$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & "$root\scripts\verify.ps1"
    if (-not $?) { throw 'Local verification failed' }
    & "$root\.venv\Scripts\python.exe" scripts/run_phase12_final.py
    if ($LASTEXITCODE -ne 0) { throw 'No accepted improvement; retain 98/120 baseline. See summary JSON.' }
} finally { Pop-Location }
