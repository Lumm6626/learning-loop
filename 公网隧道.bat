@echo off
cd /d "%~dp0"
chcp 65001 >nul
title 公网隧道 - 手机不在同一 WiFi 也能传图

where python >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] Python not found in PATH.
    pause
    exit /b 1
)

python scripts	unnel_mode.py

echo.
echo  Tunnel closed. Press any key.
pause >nul
