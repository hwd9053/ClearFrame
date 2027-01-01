@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--check" goto check
"runtime\python.exe" -E -s -B -X utf8 "app\ClearFrame.py"
if errorlevel 1 goto failed
exit /b 0
:check
"runtime\python.exe" -E -s -B -X utf8 -c "import sys;sys.path.insert(0,'app');import ClearFrame,av,PIL,engine;print(ClearFrame.probe());print('PyAV',av.__version__)"
exit /b %errorlevel%
:failed
echo ClearFrame could not start. Keep the app and runtime folders beside Start.cmd.
pause
exit /b 1
