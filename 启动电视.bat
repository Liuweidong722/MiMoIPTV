@echo off
setlocal
cd /d "%~dp0"
set ProgramFiles=C:\Program Files
set ProgramW6432=C:\Program Files
if not exist "MiMoIPTV\MiMoIPTV.exe" (
  echo Run setup.exe first, or use python main.py
  pause
  exit /b 1
)
start "" "MiMoIPTV\MiMoIPTV.exe"
