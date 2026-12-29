# -*- coding: utf-8 -*-
"""核心流水线 - 协调文件管理、AI分析、插图裁剪、文档生成"""

import os
import sys
import traceback
from pathlib import Path
from typing import List, Optional, Callable

from .config import Config
from .file_manager import FileManager, FilePair
from .ai_analyzer import AIAnalyzer, AnalysisResult
from .image_processor import ImageProcessor
from .doc_generator import DocGenerator
from .utils import is_image_file, is_pdf_file

# 尝试加载本地 OCR
try:
    from .ocr_local import read_text as local_ocr, is_available as local_ocr_ok
except ImportError:
    local_ocr = None
    local_ocr_ok = lambda: False


class Pipeline:
    """处理流水线"""

    def __init__(self, config: Optional[Config] = None):
        self.cfg = config or Config()
        self.file_mgr = FileManager(
            self.cfg.original_suffixes,
            self.cfg.clean_suffixes,
        )
        self.analyzer = AIAnalyzer(self.cfg)
        self.image_proc = ImageProcessor(
            os.path.join(self.cfg.output_dir, "插图")
        )
        self.doc_gen = DocGenerator(self.cfg.output_dir)

        # 进度回调
        self.on_progress: Optional[Callable[[str, float], None]] = None

    def run(self, orig_path: str,
            clean_path: Optional[str] = None,
            ocr_mode: bool = False,
            mark_mode: bool = False) -> dict:
        """运行完整流水线

        Args:
            orig_path: 原卷文件或目录
            clean_path: 还原卷文件或目录（可选）
            ocr_mode: 单张截图模式
            mark_mode: 标记模式

        Returns:
            {
                "success": True/False,
                "message": "...",
                "outputs": { ... },   # 生成的文档路径
                "pairs_count": N,
                "total_questions": N,
            }
        """
        self._report("开始...", 0.0)

        # 1. 扫描文件
        self._report("扫描文件中...", 0.05)
        try:
            pairs = self.file_mgr.scan_pairs(orig_path, clean_path)
        except Exception as e:
            return self._error(f"文件扫描失败: {e}")

        if not pairs:
            return self._error("没有找到可处理的文件")

        # 2. 逐对处理
        all_results = []
        image_map = {}  # page_image -> [cropped_image_paths]

        for idx, pair in enumerate(pairs):
            progress_base = 0.1 + (idx / len(pairs)) * 0.8
            self._report(f"[{idx+1}/{len(pairs)}] 预处理 {pair.paper_name}...",
                         progress_base)

            # 预处理（PDF转图片）
            try:
                pair = self.file_mgr.preprocess(pair)
            except Exception as e:
                print(f"\n  [WARN] 预处理失败: {pair.paper_name}: {e}")
                continue

            # 逐页分析
            page_results = []
            max_pages = len(pair.pages)

            for pi, page_img in enumerate(pair.pages):
                page_progress = progress_base + (pi / max_pages) * (0.8 / len(pairs))
                self._report(
                    f"[{idx+1}/{len(pairs)}] {pair.paper_name} - 分析第 {pi+1}/{max_pages} 页...",
                    page_progress,
                )

                clean_page = ""
                if pi < len(pair.clean_pages):
                    clean_page = pair.clean_pages[pi]

                # 尝试本地视觉检测红框（优先）
                if mark_mode:
                    try:
                        from .ocr_vision import detect_red_regions as cv_red, detect_diagram_in_region as cv_diag, is_available as cv_ok
                        if cv_ok():
                            regions = cv_red(page_img)
                            if regions and len(regions) > 0:
                                local_items = []
                                from .ocr_local import read_text as lt, is_available as lt_ok
                                from PIL import Image as PILImg
                                import tempfile
                                img_obj = PILImg.open(page_img)
                                pw, ph = img_obj.size
                                for r in regions:
                                    cx1 = int(r["x1"] * pw); cy1 = int(r["y1"] * ph)
                                    cx2 = int(r["x2"] * pw); cy2 = int(r["y2"] * ph)
                                    has_diag = cv_diag(page_img, r["x1"], r["y1"], r["x2"], r["y2"])
                                    text = ""
                                    if lt_ok():
                                        cropped = img_obj.crop((cx1, cy1, cx2, cy2))
                                        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
                                        cropped.save(tmp.name, format='PNG')
                                        text = lt(tmp.name)
                                        os.unlink(tmp.name)
                                    from .ai_analyzer import MistakeItem
                                    local_items.append(MistakeItem(
                                        question_number=r["question_number"],
                                        question_text=text if text else f"[{r['question_number']}]",
                                        has_diagram=has_diag,
                                        crop_x1=r["x1"], crop_y1=r["y1"],
                                        crop_x2=r["x2"], crop_y2=r["y2"],
                                        page_index=pi,
                                    ))
                                result = AnalysisResult(paper_name=pair.paper_name, items=local_items)
                                page_results.append(result)
                                print(f"  [本地] 检测到 {len(local_items)} 道题，跳过AI调用")
                                continue
                    except Exception as ex:
                        print(f"  [本地] 检测失败: {ex}")

                # 本地未成功，用AI
                result = self.analyzer.analyze(
                    orig_image=page_img,
                    clean_image=clean_page or None,
                    page_index=pi,
                    paper_name=pair.paper_name,
                    ocr_mode=ocr_mode,
                    mark_mode=mark_mode,
                )
                page_results.append(result)

                # 裁剪插图
                if not ocr_mode:
                    source_for_crop = clean_page if clean_page else page_img
                    cropped = self.image_proc.bulk_crop(source_for_crop, result.items, pair.paper_name)
                    if cropped:
                        image_map[page_img] = cropped
                        crop_idx = 0
                        for item in result.items:
                            if crop_idx >= len(cropped):
                                break
                            if not hasattr(item, 'image_paths'):
                                item.image_paths = []
                            if item.has_diagram:
                                item.image_paths.append(cropped[crop_idx])
                                crop_idx += 1

            all_results.extend(page_results)

        # 3. 生成文档
        if not all_results:
            return self._error("没有成功识别到错题")

        self._report("生成文档...", 0.95)
        try:
            outputs = self.doc_gen.generate_all(all_results, image_map)
        except Exception as e:
            return self._error(f"文档生成失败: {e}")

        self._report("完成！", 1.0)

        return {
            "success": True,
            "message": f"处理完成！共处理 {len(pairs)} 张卷子，识别到 {outputs['total_questions']} 道错题",
            "outputs": outputs,
            "pairs_count": len(pairs),
            "total_questions": outputs["total_questions"],
        }

    def _report(self, message: str, progress: float):
        """报告进度"""
        if self.on_progress:
            self.on_progress(message, progress)
        print(f"  [{int(progress*100):3d}%] {message}")

    def _error(self, message: str) -> dict:
        """返回错误结果"""
        print(f"\n  [ERR] {message}")
        return {
            "success": False,
            "message": message,
            "outputs": {},
            "pairs_count": 0,
            "total_questions": 0,
        }
