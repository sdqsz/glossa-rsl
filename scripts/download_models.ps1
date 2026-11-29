# Downloads the two MediaPipe Tasks models used for keypoint extraction.
# ~15 MB total, no admin rights required.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$models = Join-Path $root "models"
New-Item -ItemType Directory -Force -Path $models | Out-Null

$files = [ordered]@{
    "pose_landmarker_full.task" = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task"
    "hand_landmarker.task"      = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
}

foreach ($name in $files.Keys) {
    $out = Join-Path $models $name
    if ((Test-Path $out) -and ((Get-Item $out).Length -gt 1MB)) {
        Write-Host "already exists: $out"
        continue
    }
    Write-Host "downloading $name ..."
    try {
        Invoke-WebRequest -Uri $files[$name] -OutFile $out -UseBasicParsing -TimeoutSec 180
        Write-Host ("  ok: {0:N1} MB" -f ((Get-Item $out).Length / 1MB))
    }
    catch {
        Write-Warning "failed to download $name"
        Write-Host "Download it manually and put it into $models :"
        Write-Host "  $($files[$name])"
        throw
    }
}
Write-Host "models are ready in $models"
