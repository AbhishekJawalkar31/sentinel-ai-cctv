@echo off
title SENTINEL AI - Surveillance System Launcher
cd /d "%~dp0"

echo ======================================================================
echo    SENTINEL AI: CCTV Anomaly Detection & Threat Alert System
echo ======================================================================
echo.

:: 1. Check Python
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found on your system!
    echo Please install Python 3.10 or higher from https://www.python.org/
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

:: 2. Locate existing Virtual Environment (.venv or parent ..\.venv)
set "PYTHON_EXE="
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else if exist "..\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=..\.venv\Scripts\python.exe"
)

if not defined PYTHON_EXE (
    echo [SETUP] Creating Python virtual environment (.venv)...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    set "PYTHON_EXE=.venv\Scripts\python.exe"
)

:: 3. Verify Dependencies (only run pip install if a package is missing)
"%PYTHON_EXE%" -c "import streamlit, uvicorn, fastapi, cv2, requests, dotenv" >nul 2>nul
if %errorlevel% neq 0 (
    echo [SETUP] Installing dependencies from requirements.txt...
    "%PYTHON_EXE%" -m pip install -r requirements.txt --disable-pip-version-check
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install some dependencies.
        pause
        exit /b 1
    )
)

:: 4. Copy .env if not present
if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
        echo [SETUP] Created .env configuration file from template.
    )
)

:: 5. Launch Unified Runner
echo.
echo [LAUNCH] Starting SENTINEL AI System...
"%PYTHON_EXE%" start_system.py

pause
