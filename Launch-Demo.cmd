@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Constraint Relay - temporary demo. Press Ctrl+C to stop.
python -B -m constraint_relay dashboard --demo
if errorlevel 1 (
  echo The demo requires Python 3.10 or newer on PATH.
  pause
)
popd
