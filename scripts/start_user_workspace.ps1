$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:LAB_MODE='OFFLINE'
$env:LAB_DATA='synthetic'
$env:ENABLE_PAID_CALLS='0'
$env:LAB_CHUNKING='advanced'
$env:LAB_EMBEDDING_MODEL='hash-v1'
$env:LAB_CHUNK_SIZE='700'
$env:LAB_CHUNK_OVERLAP='100'
$env:LAB_OCR_ANSWER_POLICY='verify'
$env:LAB_DATA_DIR='data'
$env:SAFETY_ENABLE_SYNTHETIC_UI='1'
& .\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8002 --workers 1
