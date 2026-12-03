param([ValidateSet('Basic','Types','Both')][string]$Profile='Both')
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$m=Get-Content -Raw -Encoding UTF8 (Join-Path $root 'course\chapter15.json') | ConvertFrom-Json
$cache=Join-Path $root '.course'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
function Run-Git {
    & git @args
    if($LASTEXITCODE -ne 0){throw "Git failed: $($args[0])"}
}
$names=if($Profile -eq 'Both'){@('Basic','Types')}else{@($Profile)}
foreach($name in $names){
    $p=$m.profiles.$name
    $dest=Join-Path $cache $p.folder
    if(!(Test-Path $dest)){
        New-Item -ItemType Directory -Path $dest | Out-Null
        Run-Git -C $dest init --quiet
        Run-Git -C $dest remote add origin $m.repository
        Run-Git -C $dest remote set-url --push origin DISABLED
        Run-Git -C $dest config remote.origin.promisor true
        Run-Git -C $dest config remote.origin.partialclonefilter blob:none
        Run-Git -C $dest sparse-checkout set --cone $m.path
        Run-Git -C $dest fetch --depth=1 --filter=blob:none origin $m.revision
        Run-Git -C $dest checkout --detach FETCH_HEAD
    }
    if(!(Test-Path (Join-Path $dest '.git'))){throw "Existing directory is not a course checkout: $dest"}
    $remote=Run-Git -C $dest remote get-url origin
    $head=Run-Git -C $dest rev-parse HEAD
    if($remote -ne $m.repository -or $head -ne $m.revision){throw "Existing checkout differs from manifest; no automatic overwrite: $dest"}
    $lab=Join-Path $dest $m.path
    foreach($file in $m.required_files){
        if(!(Test-Path -LiteralPath (Join-Path $lab $file) -PathType Leaf)){throw "Missing required file: $file"}
    }
    Write-Host "COURSE_READY $name $head DB_PORT=$($p.db_port)"
    Write-Host $lab
}
Write-Host 'Source ready. No DB, API or model calls have been started.'
