#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包脚本 - 单文件 exe"""

import os, sys, shutil, subprocess, glob

def main():
    print("=" * 50)
    print("  打包错题整理工具 (单文件)")
    print("=" * 50)

    for d in ["build", "dist"]:
        if os.path.exists(d):
            shutil.rmtree(d, ignore_errors=True)

    # Find UPX
    upx_dirs = glob.glob(os.path.expanduser("~") + "/AppData/Local/**/upx*.exe", recursive=True)
    upx = upx_dirs[0] if upx_dirs else ""
    if upx:
        print(f"  UPX: {upx}")

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--windowed",
        "--name", "错题整理",
        "--add-data", f"scripts{os.pathsep}scripts",
        "--collect-data", "nicegui", "--collect-data", "PIL",
        "--hidden-import", "nicegui", "--hidden-import", "openai",
        "--hidden-import", "fitz", "--hidden-import", "docx",
        "--hidden-import", "PIL",
        "--exclude-module", "torch", "--exclude-module", "pandas",
        "--exclude-module", "gradio",
        "run_webui.py",
    ]
    if upx:
        idx = cmd.index('PyInstaller') + 1
        cmd.insert(idx, f'--upx-dir={os.path.dirname(upx)}')

    print("\n  打包中...\n")
    r = subprocess.run(cmd)
    exe = "dist/错题整理.exe"
    if os.path.exists(exe):
        mb = os.path.getsize(exe) / 1024 / 1024
        print(f"\n  [OK] {os.path.abspath(exe)} ({mb:.0f} MB)")
        print(f"  单文件！发给别人直接双击")
        print(f"  首次启动需要 10-15 秒解压，之后浏览器自动打开")
    else:
        print(f"\n  [ERR] 打包失败")

if __name__ == "__main__":
    main()
