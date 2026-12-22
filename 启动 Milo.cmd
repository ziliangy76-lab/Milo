@echo off
setlocal
cd /d "%~dp0"
if exist "Milo.exe" (
  start "" "%~dp0Milo.exe"
  exit /b 0
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo Please set up the virtual environment first. See DESKTOP.md.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "desktop.py"
