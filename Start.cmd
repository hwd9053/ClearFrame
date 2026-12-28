@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run Install.cmd first to set up ClearFrame.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 "ClearFrame.py"
