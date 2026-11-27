@echo off
cd /d "%~dp0"
rem Web version (opens in your browser). Close this window to stop.
set PYTHONUTF8=1
".venv\Scripts\python.exe" run.py
if errorlevel 1 pause