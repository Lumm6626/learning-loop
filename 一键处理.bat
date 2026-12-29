@echo off
cd /d "%~dp0"
chcp 65001 >nul
title Mistakes Pipeline (step by step)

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
echo    Mistakes pipeline - run each step separately
echo  ============================================================
echo.
echo    [1] IDENTIFY only  - 02_mistakes/<date>/截图 -> mistake set (default flow)
echo    [2] PRACTICE only  - (optional) drill from reviewed mistake JSON
echo    [3] FULL           - identify + practice (optional one click)
echo    [4] DRY-RUN        - identify only, write nothing
echo    [5] Today / date   - show project folders
echo    [6] RECORD GRADE   - after manual grading
echo    [7] REPEAT MISTAKES- scan / drill the repeated ones
echo    [0] Exit
echo.
set /p ch="  Choose (0-7): "

if "%ch%"=="0" exit /b
if "%ch%"=="1" (
    set /p d="  Date (blank = today, YYYY-MM-DD): "
    if "%d%"=="" (python scripts\pipeline.py --stage identify) else (python scripts\pipeline.py --date %d% --stage identify)
    echo. & pause & goto MENU
)
if "%ch%"=="2" (
    set /p d="  Date (blank = today): "
    set /p n="  How many questions (blank = 5): "
    if "%n%"=="" set n=5
    if "%d%"=="" (python scripts\pipeline.py --stage practice --count %n%) else (python scripts\pipeline.py --date %d% --stage practice --count %n%)
    echo. & pause & goto MENU
)
if "%ch%"=="3" (
    set /p d="  Date (blank = today): "
    if "%d%"=="" (python scripts\pipeline.py --stage all --count 5) else (python scripts\pipeline.py --date %d% --stage all --count 5)
    echo. & pause & goto MENU
)
if "%ch%"=="4" (
    set /p d="  Date (blank = today): "
    if "%d%"=="" (python scripts\pipeline.py --dry-run) else (python scripts\pipeline.py --date %d% --dry-run)
    echo. & pause & goto MENU
)
if "%ch%"=="5" (
    cls
    echo   Project folders under 02_错题文件 :
    dir /b /ad 02_错题文件
    echo.
    pause & goto MENU
)
if "%ch%"=="6" (
    set /p d="  Date (blank = today): "
    set /p m="  Marks like 1:wrong,2:ok,3-5:ok (blank = list questions): "
    if "%m%"=="" (
        if "%d%"=="" (python scripts\record_grade.py --list) else (python scripts\record_grade.py --date %d% --list)
    ) else (
        if "%d%"=="" (python scripts\record_grade.py --marks "%m%") else (python scripts\record_grade.py --date %d% --marks "%m%")
    )
    echo. & pause & goto MENU
)
if "%ch%"=="7" (
    cls
    echo    [1] scan repeated mistakes   [2] drill repeated mistakes
    set /p r="  Choose: "
    if "%r%"=="1" python scripts\repeat_mistakes.py scan
    if "%r%"=="2" (
        set /p n="  How many questions (blank = 5): "
        if "%n%"=="" set n=5
        python scripts\repeat_mistakes.py drill --count %n%
    )
    echo. & pause & goto MENU
)
goto MENU
