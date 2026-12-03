$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & "$root\scripts\verify.ps1"
    if (-not $?) { throw 'Local verification failed' }
    & "$root\.venv\Scripts\python.exe" scripts/run_scan_ingestion.py
    if ($LASTEXITCODE -ne 0) { throw 'Scan ingestion gate did not pass; see summary JSON' }
} finally { Pop-Location }
