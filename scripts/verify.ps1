$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $sha = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Git SHA check failed' }
    Write-Host "Commit: $sha"
    $env:LAB_MODE = 'OFFLINE'
    $env:LAB_DATA = 'synthetic'
    $env:ENABLE_PAID_CALLS = '0'
    $env:SAFETY_TEST_DB = '0'
    & "$root\.venv\Scripts\python.exe" -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed' }
    Push-Location "$root\frontend"
    try {
        npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'React build failed' }
    } finally {
        Pop-Location
    }
    Write-Host "LOCAL_VERIFY PASS $sha"
} finally {
    Pop-Location
}
