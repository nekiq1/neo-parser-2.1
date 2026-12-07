@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if not errorlevel 1 goto use_py
where python >nul 2>nul
if errorlevel 1 goto no_python
set "PYTHON_CMD=python"
goto python_ready

:use_py
set "PYTHON_CMD=py -3"

:python_ready
%PYTHON_CMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto python_old

%PYTHON_CMD% -m pip install -r requirements.txt
if errorlevel 1 goto build_failed
%PYTHON_CMD% -m pip install "pyinstaller>=6.10,<7" pyinstaller-hooks-contrib
if errorlevel 1 goto build_failed
%PYTHON_CMD% -m PyInstaller --noconfirm --clean --onedir --windowed --name "Neo Studio" --add-data "static;static" --add-data "assets;assets" --collect-all playwright --collect-all webview --collect-all telethon --hidden-import=playwright.async_api --hidden-import=playwright.sync_api --hidden-import=telethon.sync --exclude-module tkinter --exclude-module pandas --exclude-module numpy --exclude-module matplotlib app.py
if errorlevel 1 goto build_failed

echo Build completed. Output: dist\Neo Studio\
pause
exit /b 0

:no_python
echo Python 3.10 or newer was not found. Install it and add it to PATH.
pause
exit /b 1

:python_old
echo Python 3.10 or newer is required.
pause
exit /b 1

:build_failed
echo Build failed. Read the error message above.
pause
exit /b 1
