@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
python -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if errorlevel 1 (
  echo Python 3.11 x64 is required. See RUNBOOK.md.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto fail
set "package="
if exist "..\windows-wheels\*.whl" set "package=--no-index --find-links ..\windows-wheels"
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-input %package% --only-binary=:all: --require-hashes -r requirements-windows.lock
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
echo Setup complete. See RUNBOOK.md for private settings.
pause
exit /b 0
:fail
echo Setup failed. See RUNBOOK.md.
pause
exit /b 1
