@echo off
rem Everyday commands: .\fieldnote start, .\fieldnote posts, .\fieldnote login claude
setlocal
cd /d "%~dp0"
set "PYTHONPATH=src"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Python is not set up yet. See "Everyday use on Windows" in docs\setup-and-operations.md.
  exit /b 1
)
".venv\Scripts\python.exe" -m fieldnote %*
