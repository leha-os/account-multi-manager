@echo off
title LEHA Multi Manager (Dev Mode)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [LEHA] Setting up Python environment for first run...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Python 3.10+ not found. Please install Python from python.org.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

start "" ".venv\Scripts\pythonw.exe" "main.py"
exit /b 0
