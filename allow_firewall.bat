@echo off
chcp 65001 >nul
title Firewall - allow phone collect

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo  Need administrator rights. Re-launching with elevation...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo.
echo  ============================================================
echo    Allow inbound TCP 80 / 8080 / 5000  (all profiles)
echo  ============================================================
echo.

netsh advfirewall firewall delete rule name="LearningLoop Phone Collect 5000" >nul 2>&1
netsh advfirewall firewall delete rule name="LearningLoop Phone Collect" >nul 2>&1

netsh advfirewall firewall add rule name="LearningLoop Phone Collect" dir=in action=allow protocol=TCP localport=80,8080,5000 profile=any

echo.
echo  ------------------------------------------------------------
netsh advfirewall firewall show rule name="LearningLoop Phone Collect"
echo  ------------------------------------------------------------
echo.
echo  Done. Works on Public AND Private networks (office and home).
echo.
pause
