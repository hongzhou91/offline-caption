@echo off
cd /d "%~dp0"

if not exist "models\sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09\model.int8.onnx" (
  echo Models not found. Run setup.bat first.
  pause
  exit /b 1
)

where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 "app.py"
  exit /b 0
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "app.py"
  exit /b 0
)

echo Python 3 not found.
echo Run setup.bat first, or install Python and check "Add Python to PATH".
pause
exit /b 1
