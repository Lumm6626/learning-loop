# -*- coding: utf-8 -*-
"""插图处理 - 根据 AI 标记的坐标精确裁剪题目配图"""

import os
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image

from .ai_analyzer import MistakeItem


class ImageProcessor:
    """图片处理器 - 从试卷图片中裁剪插图区域"""

    def __init__(self, output_dir: str = "./错题集/插图"):
        self.output_dir = output_dir

    def crop_diagram(self, source_image: str,
                     item: MistakeItem,
                     paper_name: str,
                     index: int) -> Optional[str]:
        """根据 AI 标记的坐标裁剪插图

        优先使用 crop_diagram 精确坐标，如果没有则用 crop 坐标。
        如果都没有有效坐标，返回 None。
        """
        if not item.has_diagram:
            return None

        if not os.path.exists(source_image):
            return None

        try:
            img = Image.open(source_image)
            w, h = img.size

            # 优先使用 crop_diagram（精确图表坐标），其次 crop（题目区域坐标）
            has_dg = (item.crop_dg_x2 > item.crop_dg_x1 + 0.005 and
                      item.crop_dg_y2 > item.crop_dg_y1 + 0.005)
            has_crop = (item.crop_x2 > item.crop_x1 + 0.01 and
                        item.crop_y2 > item.crop_y1 + 0.01)

            if has_dg:
                fx1, fy1, fx2, fy2 = item.crop_dg_x1, item.crop_dg_y1, item.crop_dg_x2, item.crop_dg_y2
                label = "精确图表"
            elif has_crop:
                fx1, fy1, fx2, fy2 = item.crop_x1, item.crop_y1, item.crop_x2, item.crop_y2
                label = "题目区域"
            else:
                return None

            # 左右30%膨胀 + 上下20%膨胀 + 5%上移
            pad_x = max((fx2 - fx1) * 0.30, 0.08)
            pad_y = max((fy2 - fy1) * 0.20, 0.05)
            shift_up = (fy2 - fy1) * 0.05
            x1 = int(max(0, (fx1 - pad_x) * w))
            y1 = int(max(0, (fy1 - pad_y - shift_up) * h))
            x2 = int(min(1.0, (fx2 + pad_x)) * w)
            y2 = int(min(1.0, (fy2 + pad_y - shift_up)) * h)

            if x2 - x1 < 20 or y2 - y1 < 20:
                print(f"    [裁剪] 区域过小({x2-x1}x{y2-y1})，跳过")
                return None

            cropped = img.crop((x1, y1, x2, y2))

            os.makedirs(self.output_dir, exist_ok=True)
            out_path = os.path.join(
                self.output_dir,
                f"{paper_name}_q{item.question_number}_p{item.page_index+1}.png",
            )

            cropped.save(out_path, format="PNG")
            print(f"    [裁剪] [{label}] {os.path.basename(out_path)} ({x2-x1}x{y2-y1})")
            return out_path

        except Exception as e:
            print(f"    [裁剪] 失败: {e}")
            return None

    def bulk_crop(self, source_image: str,
                  items: List[MistakeItem],
                  paper_name: str) -> List[str]:
        """批量裁剪"""
        paths = []
        for i, item in enumerate(items):
            path = self.crop_diagram(source_image, item, paper_name, i)
            if path:
                paths.append(path)
        return paths
