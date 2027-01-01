@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "MODE="
if /i "%~1"=="--check" set "MODE=--check"
if /i "%~1"=="--setup" set "MODE=--setup"
set "CF_PY="
set "CF_TAG="
if not exist "launch.py" goto incomplete
if not exist "requirements.txt" goto incomplete
if not exist "ClearFrame.py" goto incomplete

rem Reuse a working project interpreter or a portable copy next to this folder.
for %%P in (".venv\Scripts\python.exe" ".venv-clearframe\Scripts\python.exe" "..\ClearFrame-1.13.1-local\ClearFrame\runtime\python.exe" "..\ClearFrame-1.13.0-local\ClearFrame\runtime\python.exe" "..\ClearFrame\runtime\python.exe") do (
    if not defined CF_PY if exist "%%~P" call :probe "%%~P"
)
if defined CF_PY goto run
rem Prefer a normal python.exe on PATH. Skip the Microsoft Store shortcut.
for %%P in (python.exe) do set "CF_PATH=%%~$PATH:P"
if defined CF_PATH if /i not "%CF_PATH%"=="%LocalAppData%\Microsoft\WindowsApps\python.exe" call :frompath
if defined CF_PY goto run
for %%V in (314 313 312) do (
    if not defined CF_PY if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" call :userpython %%V
    if not defined CF_PY if exist "%ProgramFiles%\Python%%V\python.exe" call :machinepython %%V
)
if defined CF_PY goto run
for %%P in (py.exe) do set "CF_PATH=%%~$PATH:P"
if defined CF_PATH for %%V in (3.14 3.13 3.12) do if not defined CF_PY call :launcher %%V
if defined CF_PY goto run
chcp 65001 >nul
echo 未找到可用的 64 位 Python 3.12、3.13 或 3.14。请确认已安装 Tcl/Tk，或使用免安装版。
echo Install 64-bit Python 3.12, 3.13 or 3.14 with Tcl/Tk and pip, or use the portable ZIP.
goto failed

:incomplete
chcp 65001 >nul
echo 请先完整解压源码包，保留 Start.cmd 旁的所有文件。
echo Extract the complete source ZIP before starting ClearFrame.
goto failed

:probe
set "CANDIDATE=%~1"
goto validate
:frompath
set "CANDIDATE=%CF_PATH%"
goto validate
:userpython
set "CANDIDATE=%LocalAppData%\Programs\Python\Python%1\python.exe"
goto validate
:machinepython
set "CANDIDATE=%ProgramFiles%\Python%1\python.exe"
goto validate
:launcher
set "CANDIDATE=%CF_PATH%"
set "CF_TAG=-%1"
:validate
"%CANDIDATE%" %CF_TAG% -I -B -c "import sys; (sys.version_info[:2] in ((3,12),(3,13),(3,14)) and sys.maxsize > 2**32) or sys.exit(1); import tkinter; tkinter.Tcl()" >nul 2>&1
if not errorlevel 1 set "CF_PY=%CANDIDATE%"
exit /b 0

:run
"%CF_PY%" %CF_TAG% -B -X utf8 "launch.py" %MODE%
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
if not defined MODE pause
exit /b 1
