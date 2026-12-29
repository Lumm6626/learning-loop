# -*- coding: utf-8 -*-
"""文档生成 - Markdown / Word / JSON 输出

错题集（用于重做练习）：只包含题目和插图，不包含答案和分析
JSON 数据（用于后续AI分析）：包含全部信息
"""

import os
import json
from pathlib import Path
from typing import List, Optional
from datetime import datetime
from collections import OrderedDict

from .ai_analyzer import AnalysisResult


class DocGenerator:
    """文档生成器"""

    def __init__(self, output_dir: str = "./错题集"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def generate_all(self, results: List[AnalysisResult],
                     image_map: Optional[dict] = None):
        """生成所有格式的文档

        Args:
            results: 分析结果列表（每页一个）
            image_map: {page_image_path: cropped_images} 可选
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 合并多页结果
        merged = self._merge_pages(results, image_map or {})

        # Markdown 错题集（仅题目+插图，无答案）
        md_path = os.path.join(self.output_dir, f"错题集_{timestamp}.md")
        self._generate_markdown_practice(merged, md_path)

        # Word 错题集（仅题目+插图，无答案）
        docx_path = os.path.join(self.output_dir, f"错题集_{timestamp}.docx")
        try:
            self._generate_docx_practice(merged, docx_path)
        except Exception as e:
            print(f"    [WARN] Word 生成失败: {e}")
            docx_path = ""

        # JSON 完整数据（含答案和分析，供后续分析用）
        json_path = os.path.join(self.output_dir, f"错题数据_{timestamp}.json")
        self._generate_json(merged, json_path)

        return {
            "markdown": md_path,
            "docx": docx_path,
            "json": json_path,
            "total_questions": len(merged),
            "paper_count": len(set(r.paper_name for r in results)),
        }

    def _merge_pages(self, results: List[AnalysisResult],
                     image_map: dict) -> List[dict]:
        """合并多页结果为统一的题目列表"""
        merged = []
        for result in results:
            for item in result.items:
                # 收集 item 上已挂载的插图路径（在 core.py 中设置）
                img_paths = list(getattr(item, 'image_paths', []))
                entry = {
                    "question_number": item.question_number,
                    "question_text": item.question_text,
                    "wrong_answer": item.wrong_answer or "",
                    "correct_answer": item.correct_answer or "",
                    "analysis": item.analysis or "",
                    "has_diagram": item.has_diagram,
                    "diagram_caption": item.diagram_caption or "",
                    "page_index": item.page_index,
                    "paper_name": result.paper_name or "",
                    "image_paths": img_paths,
                }
                merged.append(entry)
        return merged

    @staticmethod
    def _strip_number(text: str) -> str:
        """去掉开头的题号（如 1、 2. (1) 一、 等），保留其余内容"""
        import re
        # 去掉开头的中文数字+顿号：1、 12、 一、 二、
        text = re.sub(r'^\s*\d+[、.．）)]\s*', '', text)
        text = re.sub(r'^\s*[一二三四五六七八九十]+[、.．]\s*', '', text)
        # 去掉开头的括号编号：(1) （2） 等
        text = re.sub(r'^\s*[\(（]\d+[\)）]\s*', '', text)
        return text

    def _generate_markdown_practice(self, questions: List[dict], output_path: str):
        """生成 Markdown"""
        lines = []
        for i, q in enumerate(questions, 1):
            text = q.get("question_text", "").strip()
            text = self._strip_number(text)
            if text:
                lines.append(f"{i}、{text}")
            for img_path in q.get("image_paths", []):
                if os.path.exists(img_path):
                    rel = os.path.relpath(img_path, os.path.dirname(output_path))
                    lines.append(f"![插图]({rel})")

        content = "\n".join(lines)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [MD] 已生成: {output_path} ({len(questions)} 题)")

    def _generate_docx_practice(self, questions: List[dict], output_path: str):
        """生成 Word 文档：微软雅黑 + 去题号 + 自动编号"""
        from docx import Document
        from docx.shared import Inches, Pt
        from docx.oxml.ns import qn

        doc = Document()

        for section in doc.sections:
            section.top_margin = Inches(0.8)
            section.bottom_margin = Inches(0.8)
            section.left_margin = Inches(1.0)
            section.right_margin = Inches(1.0)

        for i, q in enumerate(questions, 1):
            text = q.get("question_text", "").strip()
            text = self._strip_number(text)
            if text:
                p = doc.add_paragraph(f"{i}、{text}")
                pf = p.paragraph_format
                pf.space_before = Pt(0)
                pf.space_after = Pt(12)
                # 设置微软雅黑
                for run in p.runs:
                    run.font.name = '微软雅黑'
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

            for img_path in q.get("image_paths", []):
                if os.path.exists(img_path):
                    try:
                        doc.add_picture(img_path, width=Inches(4.5))
                    except Exception:
                        pass

            pass  # 题间不留空行

        doc.save(output_path)
        print(f"  [DOCX] 已生成: {output_path} ({len(questions)} 题)")

    def _generate_json(self, questions: List[dict], output_path: str):
        """生成 JSON 完整数据（含答案，供后续AI分析）"""
        data = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_questions": len(questions),
            "questions": questions,
        }
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"  [JSON] 完整数据已生成: {output_path}")
