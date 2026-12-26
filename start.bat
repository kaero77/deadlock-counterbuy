@echo off
title Deadlock Counterbuy
cd /d "%~dp0"

python -c "import uvicorn" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Failed to install dependencies. Check your internet connection and try again.
        pause
        exit /b 1
    )
)

python run.py
pause
