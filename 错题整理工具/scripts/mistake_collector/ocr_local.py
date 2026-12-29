# -*- coding: utf-8 -*-
"""本地 OCR - 使用 Tesseract 读取文字"""

import os
import subprocess
from typing import Optional

try:
    import pytesseract
    from PIL import Image
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False


def find_tesseract() -> Optional[str]:
    """查找 Tesseract 安装路径"""
    paths = [
        r"C:/Program Files/Tesseract-OCR/tesseract.exe",
        r"C:/Program Files (x86)/Tesseract-OCR/tesseract.exe",
    ]
    for d in ["C:", "D:"]:
        for p in paths:
            full = os.path.join(d, p)
            if os.path.exists(full):
                return full
    result = subprocess.run(["where", "tesseract"], capture_output=True, text=True)
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip().split("\n")[0]
    return None


TESSERACT_PATH = find_tesseract()

if TESSERACT_PATH and HAS_TESSERACT:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH


def read_text(image_path: str, lang: str = "chi_sim+eng") -> str:
    """用本地 OCR 读取图片中的文字

    Args:
        image_path: 图片路径
        lang: 语言，默认中英文

    Returns:
        识别出的文字，失败返回空字符串
    """
    if not HAS_TESSERACT or not TESSERACT_PATH:
        return ""

    try:
        img = Image.open(image_path)
        text = pytesseract.image_to_string(img, lang=lang)
        # 清理空白
        text = text.strip()
        return text if len(text) > 2 else ""
    except Exception as e:
        print(f"    [OCR] 本地识别失败: {e}")
        return ""


def is_available() -> bool:
    """检查本地 OCR 是否可用"""
    return HAS_TESSERACT and TESSERACT_PATH is not None
