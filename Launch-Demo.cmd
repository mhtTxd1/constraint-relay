@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Constraint Relay - temporary demo. Press Ctrl+C to stop.
where py >nul 2>&1
if errorlevel 1 (
  python -I -B constraint_relay\runner.py dashboard --demo
) else (
  py -3 -I -B constraint_relay\runner.py dashboard --demo
)
if errorlevel 1 (
  echo The demo requires Python 3.10 or newer on PATH.
  pause
)
popd
