@echo off
chcp 65001 >nul
title 错题整理工具

echo ========================================
echo  错题整理工具 - 启动中...
echo ========================================

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERR] 请先安装 Python 3.12
    pause
    exit /b 1
)

echo [..] 检查依赖...
python -c "import nicegui; import openai; import PIL; import fitz; from docx import Document" 2>nul
if %errorlevel% neq 0 (
    echo [..] 首次运行，安装依赖...
    pip install nicegui openai python-docx PyMuPDF Pillow -q
)

echo [OK] 启动浏览器...
python run_webui.py
pause
