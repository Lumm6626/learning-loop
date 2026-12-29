@echo off
cd /d "%~dp0"
chcp 65001 >nul
title Dashboard

where python >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] Python not found in PATH.
    pause
    exit /b 1
)

python scripts\dashboard_server.py --no-browser

echo.
echo  Dashboard stopped.
pause >nul
