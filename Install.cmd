@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -3.13 -m venv .venv
if not errorlevel 1 goto deps
py -3.12 -m venv .venv
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import tkinter, av, PIL.ImageTk"
if errorlevel 1 goto fail
call Start.cmd
exit /b %errorlevel%
:fail
chcp 65001 >nul
echo Install 64-bit Python 3.12 or 3.13 with Tk, pip and the py launcher.
echo Check the error above, then run Install.cmd again.
echo 请安装 64 位 Python 3.12 或 3.13，勾选 Tk、pip 和 Python 启动器。
echo 请查看上方错误，修复后重新运行 Install.cmd。
pause
exit /b 1
