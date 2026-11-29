# Crash-safe pipeline: validate keypoints, finish extraction, train, evaluate.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts/resume.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = "C:\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

Write-Host "=== 1/4 validate keypoints ==="
& $python tools\validate_keypoints.py --delete-bad
if ($LASTEXITCODE -ne 0) { throw "validation failed" }

Write-Host "=== 2/4 extract missing keypoints ==="
& $python tools\extract_keypoints.py --workers 14
if ($LASTEXITCODE -ne 0) { throw "extraction failed" }

& $python tools\validate_keypoints.py --require-complete
if ($LASTEXITCODE -ne 0) { throw "keypoints are incomplete; re-run this script" }

Write-Host "=== 3/4 train ==="
& $python -m slovo.train --out runs\baseline --epochs 40 --workers 4
if ($LASTEXITCODE -ne 0) { throw "training failed" }

Write-Host "=== 4/4 evaluate on test ==="
& $python -m slovo.evaluate --checkpoint runs\baseline\best.pt --split test --workers 4
if ($LASTEXITCODE -ne 0) { throw "evaluation failed" }

Write-Host "done: runs\baseline\best.pt"
