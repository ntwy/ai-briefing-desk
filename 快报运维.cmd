@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "runtime=.venv\Scripts"
if exist ".use-work-layout" if exist "..\..\work\win-env\Scripts\python.exe" set "runtime=..\..\work\win-env\Scripts"
if not exist "%runtime%\python.exe" (
  echo Please run Setup-Windows.cmd first.
  pause
  exit /b 1
)
"%runtime%\python.exe" -m studio.operator
if errorlevel 1 pause
