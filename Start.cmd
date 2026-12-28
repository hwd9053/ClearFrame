@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto setup
start "" ".venv\Scripts\pythonw.exe" -X utf8 "ClearFrame.py"
exit /b %errorlevel%
:setup
chcp 65001 >nul
echo Run Install.cmd first to set up ClearFrame.
echo 请先运行 Install.cmd 安装 ClearFrame 的依赖。
pause
exit /b 1
