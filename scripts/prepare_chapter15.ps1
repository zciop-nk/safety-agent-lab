param([ValidateSet('Basic','Types','Both')][string]$Profile='Both')
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$m=Get-Content -Raw -Encoding UTF8 (Join-Path $root 'course\chapter15.json') | ConvertFrom-Json
$source=Join-Path $root $m.source_dir
$cache=Join-Path $root '.course'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$names=if($Profile -eq 'Both'){@('Basic','Types')}else{@($Profile)}
foreach($name in $names){
    $p=$m.profiles.$name
    $dest=Join-Path $cache $p.folder
    $lab=Join-Path $dest $m.path
    $marker=Join-Path $dest 'course-source.json'
    if(Test-Path $dest){
        if(!(Test-Path $marker)){throw "Existing course folder not managed by copy script. No overwrite: $dest"}
        $old=Get-Content -Raw -Encoding UTF8 $marker | ConvertFrom-Json
        if($old.revision -ne $m.revision){throw "Existing course revision differs. No overwrite: $dest"}
        foreach($f in $m.source_files){
            $from=Join-Path $source $f.path
            $to=Join-Path $lab $f.path
            if(!(Test-Path -LiteralPath $to -PathType Leaf)){throw "Missing existing file: $to"}
            if((Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash){throw "Existing source modified; no overwrite: $to"}
        }
    }else{
        foreach($f in $m.source_files){
            if(!(Test-Path -LiteralPath (Join-Path $source $f.path) -PathType Leaf)){throw "Missing tracked source: $($f.path)"}
        }
        New-Item -ItemType Directory -Path $lab -Force | Out-Null
        foreach($f in $m.source_files){
            $from=Join-Path $source $f.path
            $to=Join-Path $lab $f.path
            New-Item -ItemType Directory -Path (Split-Path -Parent $to) -Force | Out-Null
            Copy-Item -LiteralPath $from -Destination $to
        }
        @{revision=$m.revision;profile=$name;db_port=$p.db_port} | ConvertTo-Json | Set-Content -Encoding UTF8 $marker
    }
    Write-Host "COURSE_READY $name $($m.revision) DB_PORT=$($p.db_port)"
    Write-Host $lab
}
Write-Host 'Source ready. No DB, API or model calls have been started.'
