@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist ".training-libs\ultralytics" set "PYTHONPATH=%CD%\.training-libs;%PYTHONPATH%"
set "FRUIT_PYTHON=python"
if exist ".training-libs\ultralytics" for /d %%D in ("%ProgramFiles%\WindowsApps\OpenAI.CodexPrimaryRuntime.v*") do if exist "%%D\dependencies\python\python.exe" set "FRUIT_PYTHON=%%D\dependencies\python\python.exe"
"%FRUIT_PYTHON%" competition.py %*
exit /b %errorlevel%


