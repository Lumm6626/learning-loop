@echo off
cd /d "%~dp0"
chcp 65001 >nul
title Knowledge Notes

where python >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] Python not found in PATH.
    pause
    exit /b 1
)

:MENU
cls
echo.
echo  ============================================================
echo    KNOWLEDGE NOTES - build study notes from exam papers
echo  ============================================================
echo.
echo    [1] Today's papers      (full)
echo    [2] Pick a date         (full)
echo    [3] Pick a date + 3 pages (quick test)
echo    [0] Exit
echo.
echo    Source: 01_RAW\DATE\       (exam page scans)
echo    Output: notes\  +  02_MISTAKE\DATE\DOC\
echo.
set /p ch="  Choose (0-3): "

if "%ch%"=="0" exit /b
if "%ch%"=="1" (
    cls
    python scripts\knowledge_notes.py
    echo.
    pause
    goto MENU
)
if "%ch%"=="2" (
    cls
    set /p d="  Date (YYYY-MM-DD): "
    python scripts\knowledge_notes.py --date %d%
    echo.
    pause
    goto MENU
)
if "%ch%"=="3" (
    cls
    set /p d="  Date (YYYY-MM-DD): "
    python scripts\knowledge_notes.py --date %d% --max-pages 3
    echo.
    pause
    goto MENU
)
goto MENU
