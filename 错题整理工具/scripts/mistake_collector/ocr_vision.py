# -*- coding: utf-8 -*-
"""本地视觉识别 - OpenCV 检测红框和图表"""

import os
import numpy as np

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

from PIL import Image


def detect_red_regions(image_path: str) -> list:
    """检测图片中的红色标记区域（圆圈、方框）

    Returns:
        [{question_number, x1, y1, x2, y2}, ...] 坐标比例 0~1
    """
    if not HAS_CV2:
        return []

    img = cv2.imread(image_path)
    if img is None:
        return []
    h, w = img.shape[:2]

    # HSV 色域中红色有两个范围（0-10 和 170-180）
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    lower1 = np.array([0, 50, 50])
    upper1 = np.array([10, 255, 255])
    mask1 = cv2.inRange(hsv, lower1, upper1)

    lower2 = np.array([170, 50, 50])
    upper2 = np.array([180, 255, 255])
    mask2 = cv2.inRange(hsv, lower2, upper2)

    mask = cv2.bitwise_or(mask1, mask2)

    # 膨胀连接断开的笔画
    kernel = np.ones((15, 15), np.uint8)
    mask = cv2.dilate(mask, kernel, iterations=2)

    # 找轮廓
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    regions = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # 过滤太小的区域（噪点）
        if area < w * h * 0.002:
            continue

        x, y, bw, bh = cv2.boundingRect(cnt)

        # 扩大一点区域，确保框住整个题目
        pad_x = int(bw * 0.15)
        pad_y = int(bh * 0.15)
        x = max(0, x - pad_x)
        y = max(0, y - pad_y)
        bw = min(w - x, bw + pad_x * 2)
        bh = min(h - y, bh + pad_y * 2)

        regions.append({
            "question_number": "",
            "x1": x / w, "y1": y / h,
            "x2": (x + bw) / w, "y2": (y + bh) / h,
        })

    # 按从上到下排序
    regions.sort(key=lambda r: r["y1"])

    # 编号
    for i, r in enumerate(regions):
        r["question_number"] = str(i + 1)

    print(f"  [CV] 检测到 {len(regions)} 个红色标记区域")
    return regions


def detect_diagram_in_region(image_path: str, x1: float, y1: float,
                              x2: float, y2: float) -> bool:
    """检测指定区域内是否有图表（非纯文字）

    Returns:
        True 如果区域内可能有图表
    """
    if not HAS_CV2:
        return False

    img = cv2.imread(image_path)
    if img is None:
        return False
    h, w = img.shape[:2]

    # 裁剪区域
    px1 = int(x1 * w)
    py1 = int(y1 * h)
    px2 = int(x2 * w)
    py2 = int(y2 * h)
    region = img[py1:py2, px1:px2]

    if region.size == 0:
        return False

    # 转灰度 → Canny 边缘检测
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)

    # 计算边缘密度：图表通常有更多边缘（几何线条等）
    edge_density = np.sum(edges > 0) / edges.size

    # 检查颜色方差：图表比纯文字区域颜色多
    color_var = np.std(region)

    # 如果边缘密度高或颜色丰富，判断有图
    has_diagram = edge_density > 0.05 or color_var > 50

    return has_diagram


def is_available() -> bool:
    return HAS_CV2
