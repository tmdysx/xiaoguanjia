@echo off
cd /d "%~dp0"

rem First run: install Python dependencies
if not exist ".venv\Scripts\pythonw.exe" (
    echo First run, installing dependencies...
    uv sync
    if errorlevel 1 (
        echo Install failed. Check your network and try again.
        pause
        exit /b 1
    )
)

rem Start the desktop butler without a console window.
rem Log file: data folder, log.txt
start "" ".venv\Scripts\pythonw.exe" desktop.py