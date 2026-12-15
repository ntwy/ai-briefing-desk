@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "runtime=.venv\Scripts"
if exist ".use-work-layout" if exist "..\..\work\win-env\Scripts\pythonw.exe" set "runtime=..\..\work\win-env\Scripts"
if not exist "%runtime%\pythonw.exe" (
  echo Please run Setup-Windows.cmd first.
  pause
  exit /b 1
)
start "" "%runtime%\pythonw.exe" -m studio.restore_copy
