@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python environment for the first time...
    python -m venv .venv
    if errorlevel 1 (
        echo.
        echo Python 3.13 was not found on PATH.
        echo Please install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
        pause
        exit /b 1
    )
)

if not exist ".venv\.deps_ok" (
    echo Installing verified app dependencies...
    ".venv\Scripts\python.exe" -m pip install --require-hashes -r requirements.txt
    if errorlevel 1 (
        echo Failed to install dependencies. Check your internet connection and Python version ^(3.13 recommended^).
        pause
        exit /b 1
    )
    type nul > ".venv\.deps_ok"
)

if not exist "ui\dist\index.html" (
    echo Built UI not found at ui\dist\index.html.
    echo Run "npm --prefix ui ci && npm --prefix ui run build" first ^(requires Node.js^).
    pause
    exit /b 1
)

echo Starting Job Assistant...
".venv\Scripts\python.exe" gui_app.py
if errorlevel 1 pause
