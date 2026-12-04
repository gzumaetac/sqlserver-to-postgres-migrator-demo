@echo off
setlocal enabledelayedexpansion
title SQL Server -> PostgreSQL Migration Toolkit

cd /d "%~dp0\.."

set "VENV_DIR=%CD%\venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"
set "PIP_EXE=%VENV_DIR%\Scripts\pip.exe"

if not exist "%PYTHON_EXE%" (
    echo [*] Creating isolated Python virtual environment...
    python -m venv "%VENV_DIR%"
    if %errorlevel% neq 0 (
        echo [ERROR] Python 3.10+ is required to initialize the virtual environment.
        exit /b 1
    )
    echo [*] Installing dependencies from requirements.txt...
    "%PIP_EXE%" install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install dependencies.
        exit /b 1
    )
)

set "MODE=%1"
if "%MODE%"=="" set "MODE=demo"

echo [*] Running migration pipeline in '%MODE%' mode...
"%PYTHON_EXE%" -m migrator.run_pipeline --mode %MODE%
exit /b %errorlevel%
