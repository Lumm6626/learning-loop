# -*- coding: utf-8 -*-
"""错题分析器 - 读取错题集 JSON，用 AI 逐题分析错因、给出正确答案

工作流程：
  1. 先用 mistake_collector 生成错题集（仅题目+插图）
  2. 用本模块读取错题数据 JSON
  3. AI 分析每道题：正确答案、错误原因、知识点归类
  4. 生成分析报告
"""

import os
import sys
import json
import re
from pathlib import Path
from typing import List, Optional, Dict
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from scripts.mistake_collector.config import Config


ANALYSIS_PROMPT = """你是一位经验丰富的老师，正在分析学生的错题。

我会给你一道题目，请分析以下内容：
1. 这道题的正确答案是什么？
2. 学生为什么可能做错？
3. 这道题考察的知识点是什么？（如"一元二次方程求根公式"、"英语过去完成时"等）
4. 给出一条具体的改进建议

请严格按JSON格式回复：
```json
{
  "correct_answer": "正确答案",
  "error_reason": "错误原因分析",
  "knowledge_point": "知识点名称",
  "suggestion": "改进建议"
}
```

请用中文回复。注意：你的回复中不要包含题目原文，只输出JSON。"""


class MistakeAnalyzer:
    """错题分析器"""

    def __init__(self, config: Optional[Config] = None):
        self.cfg = config or Config()

    def analyze_json(self, json_path: str, output_dir: Optional[str] = None) -> str:
        """分析 JSON 错题数据文件，生成分析报告

        Args:
            json_path: 错题数据 JSON 文件路径
            output_dir: 输出目录（默认使用 JSON 所在目录）

        Returns:
            分析报告文件路径
        """
        if not os.path.exists(json_path):
            raise FileNotFoundError(f"文件不存在: {json_path}")

        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        questions = data.get("questions", [])
        if not questions:
            raise ValueError("JSON 文件中没有题目数据")

        print(f"\n[分析] 加载了 {len(questions)} 道错题，开始 AI 分析...")

        output_dir = output_dir or os.path.dirname(json_path)
        os.makedirs(output_dir, exist_ok=True)

        # 逐题分析
        analyzed = []
        for i, q in enumerate(questions, 1):
            q_text = q.get("question_text", "")
            if not q_text:
                continue

            print(f"  [{i}/{len(questions)}] 分析中..." + (f" {q_text[:30]}..." if len(q_text) > 30 else f" {q_text}"))

            result = self._analyze_single(q_text)
            if result:
                q["correct_answer"] = result.get("correct_answer", q.get("correct_answer", ""))
                q["analysis"] = result.get("error_reason", q.get("analysis", ""))
                q["knowledge_point"] = result.get("knowledge_point", "")
                q["suggestion"] = result.get("suggestion", "")
                analyzed.append(q)

        # 生成分析报告
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = os.path.join(output_dir, f"错题分析_{timestamp}.md")
        self._generate_report(analyzed, report_path)

        # 同时输出带分析的 JSON
        full_json = os.path.join(output_dir, f"错题分析_{timestamp}.json")
        with open(full_json, "w", encoding="utf-8") as f:
            data["questions"] = analyzed
            data["analyzed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            json.dump(data, f, ensure_ascii=False, indent=2)

        print(f"\n[分析] 完成！分析报告: {report_path}")
        return report_path

    def _analyze_single(self, question_text: str) -> Optional[dict]:
        """分析单道题"""
        provider = self.cfg.ai_provider
        api_key = self.cfg.get_api_key()
        model = self.cfg.get_model()

        if not api_key:
            raise ValueError(f"[ERR] 未设置 {provider} 的 API Key")

        try:
            if provider == "anthropic":
                return self._call_anthropic(api_key, model, question_text)
            else:
                return self._call_openai_compat(api_key, model, provider, question_text)
        except Exception as e:
            print(f"    [WARN] 分析失败: {e}")
            return None

    def _call_openai_compat(self, api_key: str, model: str, provider: str,
                            question_text: str) -> Optional[dict]:
        from openai import OpenAI

        base_map = {
            "opencode-go": "https://opencode.ai/zen/go/v1",
            "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "deepseek": "https://api.deepseek.com/v1",
            "openai": "https://api.openai.com/v1",
        }
        base_url = base_map.get(provider, base_map["qwen"])
        # opencode 网关需要专属请求头
        extra_headers = self.cfg.get_extra_headers()
        client = OpenAI(api_key=api_key, base_url=base_url,
                        default_headers=extra_headers or None)

        user_msg = f"请分析这道错题：\n\n{question_text}"

        response = client.chat.completions.create(
            model=model,
            max_tokens=1024,
            temperature=0.3,
            messages=[
                {"role": "system", "content": ANALYSIS_PROMPT},
                {"role": "user", "content": user_msg},
            ],
        )
        return self._parse_response(response.choices[0].message.content)

    def _call_anthropic(self, api_key: str, model: str,
                        question_text: str) -> Optional[dict]:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)

        user_msg = f"请分析这道错题：\n\n{question_text}"

        message = client.messages.create(
            model=model,
            max_tokens=1024,
            temperature=0.3,
            system=ANALYSIS_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        return self._parse_response(message.content[0].text)

    def _parse_response(self, text: str) -> Optional[dict]:
        """解析 AI 返回的 JSON"""
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_match = re.search(r'\{.*\}', text, re.DOTALL)
            if json_match:
                json_str = json_match.group()
            else:
                return None
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            return None

    def _generate_report(self, questions: List[dict], output_path: str):
        """生成分析报告 Markdown"""
        lines = []
        lines.append("# 错题分析报告")
        lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("")
        lines.append(f"共分析 **{len(questions)}** 道错题")
        lines.append("---")
        lines.append("")

        from collections import Counter
        kp_counter = Counter()

        for i, q in enumerate(questions, 1):
            lines.append(f"## {i}. 题目")
            lines.append("")
            lines.append(q.get("question_text", "").strip())
            lines.append("")

            # 插图
            for img_path in q.get("image_paths", []):
                if os.path.exists(img_path):
                    rel = os.path.relpath(img_path, os.path.dirname(output_path))
                    lines.append(f"![插图]({rel})")
                    lines.append("")

            correct = q.get("correct_answer", "") or q.get("correct_answer", "")
            if correct:
                lines.append(f"- **正确答案**: {correct}")
            reason = q.get("analysis", "")
            if reason:
                lines.append(f"- **错误原因**: {reason}")
            kp = q.get("knowledge_point", "")
            if kp:
                lines.append(f"- **知识点**: {kp}")
                kp_counter[kp] += 1
            suggestion = q.get("suggestion", "")
            if suggestion:
                lines.append(f"- **改进建议**: {suggestion}")

            lines.append("")
            lines.append("---")
            lines.append("")

        # 知识点统计
        if kp_counter:
            lines.append("## 知识点分布")
            lines.append("")
            lines.append("| 知识点 | 错题数 |")
            lines.append("|--------|--------|")
            for kp, count in kp_counter.most_common():
                bar = "█" * min(count, 20)
                lines.append(f"| {kp} | {bar} {count} |")
            lines.append("")

        content = "\n".join(lines)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
