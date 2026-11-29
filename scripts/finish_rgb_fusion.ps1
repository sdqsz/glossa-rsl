# One-command continuation: train RGB head, tune fusion on val, evaluate on test.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts/finish_rgb_fusion.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = "C:\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

Write-Host "=== 1/3 RGB head ==="
& $python -m slovo.train_rgb --out runs\rgb --epochs 50 --batch-size 64 --workers 4 --patience 20
if ($LASTEXITCODE -ne 0) { throw "RGB training failed" }

Write-Host "=== 2/3 fusion alpha on val ==="
& $python tools\fuse_models.py --split val --out runs\fusion
if ($LASTEXITCODE -ne 0) { throw "fusion val failed" }

Write-Host "=== 3/3 fusion metrics on test ==="
& $python tools\fuse_models.py --split test --out runs\fusion
if ($LASTEXITCODE -ne 0) { throw "fusion test failed" }

Write-Host "done: runs\rgb\best.pt, runs\fusion\metrics_test.json"
