@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] The virtual environment does not exist.
    echo Run setup_venv.bat first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" main2.py
if errorlevel 1 (
    echo.
    echo [ERROR] The scheduled application exited with an error.
    pause
    exit /b 1
)
