@echo off
setlocal
cd /d "%~dp0"

if exist "Neo Studio.exe" (
    start "" "Neo Studio.exe"
    exit /b 0
)

where py >nul 2>nul
if not errorlevel 1 goto use_py
where python >nul 2>nul
if errorlevel 1 goto no_python
set "PYTHON_CMD=python"
goto python_ready

:use_py
set "PYTHON_CMD=py -3"

:python_ready
%PYTHON_CMD% --version
if errorlevel 1 goto python_failed
%PYTHON_CMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto python_old

if not exist ".venv\Scripts\python.exe" (
    echo Creating local Python environment...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto venv_failed
)

.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto dependencies_failed

.venv\Scripts\python.exe app.py
if errorlevel 1 goto app_failed
exit /b 0

:no_python
echo Python 3.10 or newer was not found.
echo Install Python from https://www.python.org/downloads/windows/
echo During setup, enable the option to add Python to PATH.
pause
exit /b 1

:python_failed
echo Python could not be started. Reinstall Python 3.10 or newer.
pause
exit /b 1

:python_old
echo Python 3.10 or newer is required.
pause
exit /b 1

:venv_failed
echo Failed to create the local Python environment.
pause
exit /b 1

:dependencies_failed
echo Failed to install dependencies. Check your internet connection and try again.
pause
exit /b 1

:app_failed
echo Neo Studio closed with an error. Check the message above.
pause
exit /b 1
