# Compile the le.codes project after model-selector changes.
# Usage: powershell -ExecutionPolicy Bypass -File scripts/build_app.ps1
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "le_project")
& lecodes compile -o app_modified.js 2>$null
if ($LASTEXITCODE -ne 0) { throw "lecodes compile failed" }
Write-Host "built: le_project/app_modified.js"
