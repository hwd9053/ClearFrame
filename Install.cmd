@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -3 -m venv .venv
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import tkinter, av, PIL.ImageTk"
if errorlevel 1 goto fail
call Start.cmd
exit /b %errorlevel%
:fail
echo Install 64-bit Python 3.12 or 3.13 with Tk, pip and the py launcher.
echo Check the error above, then run Install.cmd again.
pause
exit /b 1
