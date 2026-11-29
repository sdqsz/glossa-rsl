# Start the Python recognition backend used by the le.codes app.
# Usage: powershell -ExecutionPolicy Bypass -File scripts/run_backend.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = "C:\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python -m uvicorn server.app:app --host 0.0.0.0 --port 8010
