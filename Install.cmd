@echo off
setlocal
rem Compatibility entry point for older instructions.
pushd "%~dp0" || exit /b 1
set "MODE="
if /i "%~1"=="--check" set "MODE=--check"
if /i "%~1"=="--setup" set "MODE=--setup"
call Start.cmd %MODE%
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%
