# Checks the Python environment and optionally downloads MediaPipe models.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

$python = "C:\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

Write-Host "python: $python"
& $python -c @"
import sys
print('version', sys.version.split()[0])
import numpy, cv2, torch
print('numpy', numpy.__version__)
print('opencv', cv2.__version__)
print('torch', torch.__version__, 'cuda', torch.cuda.is_available())
if torch.cuda.is_available():
    print('gpu', torch.cuda.get_device_name(0))
import mediapipe
print('mediapipe', mediapipe.__version__)
"@

if ($LASTEXITCODE -ne 0) {
    Write-Warning "Some packages are missing."
    Write-Host @"
Install (Python 3.12 is recommended; 3.14 has no PyTorch wheels yet):

  uv venv --python 3.12 .venv
  .\.venv\Scripts\Activate.ps1
  uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
  uv pip install -r requirements.txt

Then re-run this script with:
  .\.venv\Scripts\python.exe tools\prepare_data.py
"@
    exit 1
}

$answer = Read-Host "Download MediaPipe pose/hand models now? [y/N]"
if ($answer -match '^[yY]') {
    & (Join-Path $PSScriptRoot "download_models.ps1")
} else {
    Write-Host "Skipped. Later run: powershell -ExecutionPolicy Bypass -File scripts/download_models.ps1"
}

Write-Host ""
Write-Host "Next steps:"
Write-Host "  $python tools\prepare_data.py"
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1"
Write-Host "  $python tools\extract_keypoints.py --workers 14"
Write-Host "  $python -m slovo.train --out runs\baseline --epochs 40"
