@echo off
cd /d "%~dp0"

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python 3.10+ not found.
  echo Install from https://www.python.org/downloads/
  echo During installation, check "Add Python to PATH".
  pause
  exit /b 1
)

echo Using: %PY%
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
%PY% scripts\download_models.py

echo.
echo Done. Double-click run.bat to start.
pause
