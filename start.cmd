@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please set up the project environment first. See README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -B -m paperdock serve --open
if errorlevel 1 pause
