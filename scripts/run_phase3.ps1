param([string]$ExternalPack)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & "$root\scripts\verify.ps1"
    if (-not $?) { throw 'Local verification failed' }
    $extra = @()
    if ($ExternalPack) { $extra = @('--external-pack',$ExternalPack) }
    & "$root\.venv\Scripts\python.exe" scripts/run_phase3.py @extra
    if ($LASTEXITCODE -ne 0) { throw 'Fresh regression gate failed; do not deploy. See summary JSON.' }
} finally { Pop-Location }
