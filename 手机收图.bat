@echo off
cd /d "%~dp0"
chcp 65001 >nul
title Phone Collect

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo  [ERROR] Python was not found in PATH.
    echo  Install Python or add it to PATH, then retry.
    echo.
    pause
    exit /b 1
)

python scripts\phone_collect.py --port auto

echo.
echo  Server stopped. Press any key to close.
pause >nul
