@echo off
setlocal
cd /d "%~dp0"
set "P=.venv\Scripts\python.exe"
if not exist "%P%" goto missing
if /i "%~1"=="--check" goto check
"%P%" -B -X utf8 ClearFrame.py
if errorlevel 1 goto failed
exit /b 0
:check
"%P%" -B -X utf8 -c "import ClearFrame,av,PIL,engine;print(ClearFrame.probe());print('PyAV',av.__version__)"
exit /b %errorlevel%
:missing
echo Run Install.cmd first, or use the portable package.
:failed
pause
exit /b 1
