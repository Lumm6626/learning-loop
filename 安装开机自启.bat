@echo off
cd /d "%~dp0"
chcp 65001 >nul
title 手机收图 - 安装开机自启

where python >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] 找不到 Python，请先装 Python 或加到 PATH
    pause
    exit /b 1
)

python scripts\autostart_phone_collect.py install

echo.
echo  装好后：电脑开机收图服务就在后台常驻（无窗口），
echo  手机直接打开就能传图，不用再双击「手机收图.bat」。
echo.
pause
