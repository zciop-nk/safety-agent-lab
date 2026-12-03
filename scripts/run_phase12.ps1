param([switch]$IncludeCrossEncoder)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & "$root\scripts\verify.ps1"
    if (-not $?) { throw 'Local verification failed' }
    $argsList = @()
    if ($IncludeCrossEncoder) {
        $embed = "$root\.venv-embedding\Scripts\python.exe"
        $model = "$root\data\models\mmarco-mMiniLMv2-L12-H384-v1"
        $env:HF_HUB_DISABLE_TELEMETRY = '1'
        & $embed -c "from huggingface_hub import snapshot_download; print(snapshot_download(repo_id='cross-encoder/mmarco-mMiniLMv2-L12-H384-v1', revision='265d6fb9678e8fc6b1adeda526533b2a1f1a7f07', local_dir='data/models/mmarco-mMiniLMv2-L12-H384-v1', allow_patterns=['config.json','model.safetensors','tokenizer.json','tokenizer_config.json','sentencepiece.bpe.model','special_tokens_map.json']))"
        if ($LASTEXITCODE -ne 0) {
            Write-Warning 'Cross-encoder download failed. Running other candidates.'
            $argsList = @('--cross-download-failed')
        } else {
            $argsList = @('--cross-python',$embed,'--cross-model',$model)
        }
    }
    & "$root\.venv\Scripts\python.exe" scripts/run_phase12.py @argsList
    if ($LASTEXITCODE -ne 0) { throw 'Phase12 improvement gate did not pass; see summary JSON' }
} finally { Pop-Location }
