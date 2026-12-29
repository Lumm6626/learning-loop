@echo off
cd /d "%~dp0"
chcp 65001 >nul
title 手机收图 - 卸载开机自启

where python >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] 找不到 Python
    pause
    exit /b 1
)

python scripts\autostart_phone_collect.py uninstall
python scripts\autostart_phone_collect.py status

echo.
pause
