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

rem First run: install the Electron shell (needs Node.js; without it the old window is used)
if not exist "×ÀÃæ¿Ç\node_modules\electron\dist\electron.exe" (
    where npm >nul 2>nul && (
        echo Installing the desktop shell, please wait...
        pushd "×ÀÃæ¿Ç"
        call npm install --no-audit --no-fund
        if not exist "node_modules\electron\dist\electron.exe" node node_modules\electron\install.js
        popd
    )
)

rem Start the desktop butler without a console window.
rem Log file: data folder, log.txt
start "" ".venv\Scripts\pythonw.exe" desktop.py