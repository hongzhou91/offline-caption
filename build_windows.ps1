param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

& $Python -m pip install -r requirements.txt
& $Python -m pip install pyinstaller

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name OfflineCaption `
    --icon "assets\icon.ico" `
    --collect-all sherpa_onnx `
    --collect-all onnxruntime `
    --collect-all sounddevice `
    "app.py"

$dist = Join-Path $root "dist\OfflineCaption"
$distModels = Join-Path $dist "models"
New-Item -ItemType Directory -Force -Path $distModels | Out-Null

Copy-Item `
    -LiteralPath (Join-Path $root "models\sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09") `
    -Destination $distModels `
    -Recurse `
    -Force
Copy-Item `
    -LiteralPath (Join-Path $root "models\silero_vad.onnx") `
    -Destination $distModels `
    -Force

Copy-Item -LiteralPath "LICENSE", "MODEL_LICENSE", "THIRD_PARTY_NOTICES.md" -Destination $dist -Force
Copy-Item -LiteralPath "packaging\使用说明.txt" -Destination $dist -Force

$size = (Get-ChildItem -LiteralPath $dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Build complete: {0} ({1:N1} MB)" -f $dist, $size)
