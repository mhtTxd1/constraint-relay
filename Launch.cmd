@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
  python -I -B constraint_relay\runner.py setup
) else (
  py -3 -I -B constraint_relay\runner.py setup
)
if errorlevel 1 (
  echo Requires Python 3.10+ with Tk, or download the Windows portable ZIP.
  pause
)
popd
