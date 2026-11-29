# Start the Python recognition backend used by the le.codes app.
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts/run_backend.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/run_backend.ps1 -Gpu
# CPU-only server: set GLOSSA_SLOVO=0 to skip the 134 MB Slovo model.
param([switch]$Gpu)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = "C:\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

if (-not $env:GLOSSA_THREADS) { $env:GLOSSA_THREADS = "2" }
$env:OMP_NUM_THREADS = $env:GLOSSA_THREADS
$env:GLOSSA_SLOVO_THREADS = $env:GLOSSA_THREADS
if ($Gpu) {
    $env:GLOSSA_DEVICE = "cuda"
    $env:GLOSSA_SLOVO_PROVIDER = "cuda"
} else {
    $env:GLOSSA_DEVICE = "cpu"
    $env:GLOSSA_SLOVO_PROVIDER = "cpu"
}

& $python -m uvicorn server.app:app --host 0.0.0.0 --port 8010 --workers 1
