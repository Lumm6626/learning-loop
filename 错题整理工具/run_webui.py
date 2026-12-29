#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""错题整理工具 - 启动入口"""

import sys, io, os

# PyInstaller --windowed 模式：sys.stdout 为 None，补上避免 uvicorn 崩溃
if sys.stdout is None:
    sys.stdout = io.StringIO()
if sys.stderr is None:
    sys.stderr = io.StringIO()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    from scripts.mistake_collector.webui import main
    main()
