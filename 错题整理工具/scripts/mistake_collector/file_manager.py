# -*- coding: utf-8 -*-
"""文件管理 - 文件配对、预处理、格式校验"""

import os
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass, field

from .utils import is_image_file, is_pdf_file, pdf_to_images


@dataclass
class FilePair:
    """一对文件：原卷 + 还原卷（可选）"""
    original: str                       # 原卷路径
    clean: str = ""                     # 还原卷路径（可选）
    paper_name: str = ""                # 卷子名称
    pages: List[str] = field(default_factory=list)     # 处理后的页面图片
    clean_pages: List[str] = field(default_factory=list)


class FileManager:
    """文件管理器 - 扫描、配对、预处理"""

    def __init__(self, orig_suffixes=None, clean_suffixes=None):
        self.orig_suffixes = orig_suffixes or [
            "_original", "_原卷", "_原图", "_原", "_marked",
            "_answer", "_作答", "_批改",
        ]
        self.clean_suffixes = clean_suffixes or [
            "_clean", "_还原", "_空白", "_new", "_restored", "_empty",
        ]

    def scan_pairs(self, orig_path: str,
                   clean_path: Optional[str] = None) -> List[FilePair]:
        """扫描输入路径，返回配对的 FilePair 列表

        Args:
            orig_path: 原卷文件或目录
            clean_path: 还原卷文件或目录（可选）
        """
        orig_is_single = os.path.isfile(orig_path)

        if orig_is_single:
            # 单文件模式
            pair = FilePair(original=orig_path)
            if clean_path and os.path.isfile(clean_path):
                pair.clean = clean_path
            pair.paper_name = self._extract_name(orig_path)
            return [pair]

        # 目录模式
        if not os.path.isdir(orig_path):
            raise ValueError(f"路径不存在: {orig_path}")

        orig_dir = Path(orig_path)
        orig_files = sorted([f for f in orig_dir.iterdir() if f.is_file() and
                             (is_image_file(str(f)) or is_pdf_file(str(f)))])

        if not orig_files:
            raise ValueError(f"目录中没有支持的图片/PDF文件: {orig_path}")

        # 如果提供了还原卷目录，尝试配对
        clean_map = {}
        if clean_path and os.path.isdir(clean_path):
            clean_dir = Path(clean_path)
            for f in clean_dir.iterdir():
                if f.is_file() and (is_image_file(str(f)) or is_pdf_file(str(f))):
                    stem = self._stem_without_suffix(f.name, self.clean_suffixes)
                    clean_map[stem] = str(f)

        pairs = []
        for orig_f in orig_files:
            stem = self._stem_without_suffix(orig_f.name, self.orig_suffixes)
            pair = FilePair(
                original=str(orig_f),
                clean=clean_map.get(stem, ""),
                paper_name=stem,
            )
            pairs.append(pair)

        # 统计配对情况
        paired = sum(1 for p in pairs if p.clean)
        total = len(pairs)
        print(f"  [文件] 扫描到 {total} 个文件, {paired}/{total} 配对还原卷")

        return pairs

    def preprocess(self, pair: FilePair) -> FilePair:
        """预处理：PDF 转图片

        Returns:
            更新后的 FilePair（pages/clean_pages 字段填好）
        """
        # 处理原卷
        if is_pdf_file(pair.original):
            from tempfile import mkdtemp
            tmp_dir = mkdtemp(prefix="mistake_orig_")
            pair.pages = pdf_to_images(pair.original, tmp_dir)
        else:
            pair.pages = [pair.original]

        # 处理还原卷
        if pair.clean:
            if is_pdf_file(pair.clean):
                from tempfile import mkdtemp
                tmp_dir = mkdtemp(prefix="mistake_clean_")
                pair.clean_pages = pdf_to_images(pair.clean, tmp_dir)
            else:
                pair.clean_pages = [pair.clean]

        return pair

    def _extract_name(self, filepath: str) -> str:
        """从文件路径提取卷子名称"""
        stem = os.path.splitext(os.path.basename(filepath))[0]
        for s in self.orig_suffixes:
            if stem.endswith(s):
                stem = stem[:-len(s)]
                break
        return stem

    def _stem_without_suffix(self, fname: str, suffixes: List[str]) -> str:
        """去掉文件名中的后缀标记"""
        stem = Path(fname).stem
        for s in sorted(suffixes, key=len, reverse=True):
            if stem.endswith(s):
                return stem[:-len(s)]
        return stem
