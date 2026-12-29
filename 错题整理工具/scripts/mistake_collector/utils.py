# -*- coding: utf-8 -*-
"""工具函数 - 图片编码、PDF转换、文件处理"""

import os
import base64
import tempfile
import shutil
from pathlib import Path
from typing import List, Tuple, Optional

from PIL import Image
import fitz  # PyMuPDF


def encode_image(image_path: str,
                 max_size: int = 1600,
                 quality: int = 85) -> Tuple[str, str]:
    """读取图片并Base64编码

    Returns:
        (base64_str, media_type)
    """
    img = Image.open(image_path)

    # 统一转 RGB
    if img.mode == "RGBA":
        img = img.convert("RGB")
    elif img.mode == "P":
        img = img.convert("RGB")

    # 等比缩放
    w, h = img.size
    if max(w, h) > max_size:
        scale = max_size / max(w, h)
        new_w, new_h = int(w * scale), int(h * scale)
        img = img.resize((new_w, new_h), Image.LANCZOS)

    # 压缩为 JPEG
    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    tmp_name = tmp.name
    tmp.close()
    img.save(tmp_name, format="JPEG", quality=quality, optimize=True)

    with open(tmp_name, "rb") as f:
        data = f.read()
    os.unlink(tmp_name)

    return base64.b64encode(data).decode("utf-8"), "image/jpeg"


def pdf_to_images(pdf_path: str,
                  output_dir: Optional[str] = None,
                  dpi: int = 200) -> List[str]:
    """将 PDF 转换为多张图片

    Returns:
        图片路径列表
    """
    if output_dir is None:
        output_dir = tempfile.mkdtemp(prefix="mistake_pdf_")
    else:
        os.makedirs(output_dir, exist_ok=True)

    doc = fitz.open(pdf_path)
    image_paths = []
    base = os.path.splitext(os.path.basename(pdf_path))[0]

    for page_num, page in enumerate(doc):
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat)
        out_path = os.path.join(output_dir, f"{base}_page_{page_num+1}.png")
        pix.save(out_path)
        image_paths.append(out_path)

    doc.close()
    return image_paths


def is_image_file(path: str) -> bool:
    """判断是否为支持的图片格式"""
    ext = os.path.splitext(path.lower())[1]
    return ext in (".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp")


def is_pdf_file(path: str) -> bool:
    """判断是否为 PDF"""
    return path.lower().endswith(".pdf")


def ensure_dir(path: str) -> str:
    """确保目录存在"""
    Path(path).mkdir(parents=True, exist_ok=True)
    return path


def cleanup_temp_dirs(dirs: List[str]):
    """清理临时目录"""
    for d in dirs:
        try:
            if os.path.isdir(d):
                shutil.rmtree(d)
        except Exception:
            pass
