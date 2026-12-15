@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python environment for the first time...
    python -m venv .venv
    if errorlevel 1 (
        echo.
        echo Python 3.11+ was not found on PATH.
        echo Please install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
        pause
        exit /b 1
    )
    echo Installing app dependencies...
    ".venv\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 (
        echo Retrying with flexible requirements.in...
        ".venv\Scripts\pip.exe" install -r requirements.in
        if errorlevel 1 (
            echo Failed to install dependencies.
            pause
            exit /b 1
        )
    )
)

echo Starting Job Assistant...
".venv\Scripts\python.exe" gui_app.py
if errorlevel 1 pause
