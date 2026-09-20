@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"

if not exist "%PYTHON_EXE%" (
    echo [ERROR] Python 3.12 was not found:
    echo         %PYTHON_EXE%
    echo Install Python 3.12 with Tcl/Tk support, then run this file again.
    pause
    exit /b 1
)

"%PYTHON_EXE%" -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] This Python installation does not include tkinter.
    echo Modify the Python 3.12 installation and enable "tcl/tk and IDLE".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv...
    "%PYTHON_EXE%" -m venv .venv
    if errorlevel 1 goto :failed
)

echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo Setup completed successfully. Run run.bat to start the application.
pause
exit /b 0

:failed
echo.
echo [ERROR] Virtual environment setup failed.
pause
exit /b 1
