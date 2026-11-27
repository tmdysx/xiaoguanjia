@echo off
cd /d "%~dp0"
echo.
echo  Restore the butler to the last version that started successfully.
echo  (Your chats, memories and files in the data folder are NOT touched.)
echo.
git rev-parse -q --verify last-good >nul
if errorlevel 1 (
    echo  No good version has been recorded yet.
    pause
    exit /b 1
)
rem Close only the butler (desktop.py / run.py), never other Python programs
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match '(\\\.venv\\Scripts|\\Python312)\\pythonw?\.exe\x22?\s+(desktop|run)\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
git checkout last-good -- .
git commit -q -am "restore: back to last-good" >nul 2>nul
echo  Done. Starting the butler...
start "" ".venv\Scripts\pythonw.exe" desktop.py
timeout /t 3 >nul