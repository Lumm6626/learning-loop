# -*- coding: utf-8 -*-
"""AI 视觉分析 - 识别错题位置、提取题目文本、标记插图区域"""

import json
import re
from typing import List, Optional, Dict, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime

from .config import Config
from .utils import encode_image


@dataclass
class MistakeItem:
    """AI 识别出的一道错题"""
    question_number: str = ""
    question_text: str = ""
    wrong_answer: str = ""
    correct_answer: str = ""
    analysis: str = ""
    has_diagram: bool = False
    diagram_caption: str = ""
    crop_x1: float = 0.0    # 题目区域裁剪坐标（百分比 0-1）
    crop_y1: float = 0.0
    crop_x2: float = 0.0
    crop_y2: float = 0.0
    crop_dg_x1: float = 0.0  # 图表精确裁剪坐标（如果AI返回了crop_diagram）
    crop_dg_y1: float = 0.0
    crop_dg_x2: float = 0.0
    crop_dg_y2: float = 0.0
    page_index: int = 0


@dataclass
class AnalysisResult:
    """一张卷子的分析结果"""
    paper_name: str = ""
    page_count: int = 0
    items: List[MistakeItem] = field(default_factory=list)
    raw_response: str = ""


class AIAnalyzer:
    """AI 视觉分析器"""

    # 核心 Prompt - 单图模式（只有原卷）
    PROMPT_SINGLE = """你是一位专业的试卷分析助手。我将给你一张学生的原始答卷（有批改痕迹的照片）。

请做以下事情：
1. 仔细识别批改标记（红圈、X符号、扣分标记、叉号等），找出所有做错的题目
2. 从试卷的印刷体中读取题目的完整文本（忽略学生的手写答案）
3. 判断每道题是否有配图/图表/图形
4. 如果有图，估算它在图片中的位置坐标

请严格按以下JSON格式返回：

```json
{
  "wrong_questions": [
    {
      "question_number": "题号（如"3"或"三"）",
      "question_text": "完整的题目文字内容",
      "wrong_answer": "学生写的错误答案（如果有）",
      "correct_answer": "正确答案",
      "analysis": "错误原因分析",
      "has_diagram": true或false,
      "diagram_caption": "图的描述",
      "crop": {"x1": 0.1, "y1": 0.2, "x2": 0.8, "y2": 0.5}
    }
  ],
  "total_questions": 总题数,
  "wrong_count": 错题数
}
```

关于 crop 坐标：
- 表示图中包含该题插图区域的边界框
- x1,y1 是左上角（值 0-1），x2,y2 是右下角
- 如果没有图，crop 用 null

注意：只列出做错的题目，不要列正确的题目。请用中文回复。"""

    # 核心 Prompt - 双图模式（原卷+还原卷）
    PROMPT_DUAL = """你是一位专业的试卷分析助手。我将给你两张图片：
1. 第一张是【学生原始答卷】- 有批改痕迹，请找出所有做错的题目
2. 第二张是【还原版空白试卷】- 干净的未作答版本，用于提取完整的题目文本

请做以下事情：
1. 从原卷识别批改标记，找出所有错题
2. 从还原卷提取对应的完整题目文本
3. 判断是否有配图，并给出裁剪坐标

请严格按以下JSON格式返回：

```json
{
  "wrong_questions": [
    {
      "question_number": "题号",
      "question_text": "完整的题目文字内容（从还原卷提取）",
      "wrong_answer": "学生的错误答案",
      "correct_answer": "正确答案",
      "analysis": "错误原因分析",
      "has_diagram": true或false,
      "diagram_caption": "图的描述",
      "crop": {"x1": 0.1, "y1": 0.2, "x2": 0.8, "y2": 0.5}
    }
  ],
  "total_questions": 总题数,
  "wrong_count": 错题数
}
```

注意：crop 坐标针对的是【还原卷】图片中插图的位置。
只列出做错的题目。请用中文回复。"""

    # 标记模式 Prompt
    PROMPT_MARK = """你是一个试卷分析助手。用户在一张空白卷子上用红色框标记了错题范围。

注意：一个红框内可能包含多道题目。你的任务不是按红框数量来数，而是：
1. 找到所有被红色框/圆圈标记的区域
2. 读取每个红框内的完整文字
3. 根据文字中的题号（如 1、2、3、 或 (1)(2) 等）拆分成独立的题目
4. 每道题单独列出
5. 判断每道题的红框区域内是否有任何下图：图表、统计图、几何图形、函数图像、表格、线段图、树状图、流程图、插图、照片——只要不是纯文字排列就算有图。有图必须设 has_diagram=true，并给 crop 框住整个图（框范围要大，把图四周的空白也包含进去）。每个红框里可能有多张图，把多张图合在一起用一个大 crop 框住所有图。

例如，如果一个红框内包含：
  1、题目A的文字...
  2、题目B的文字...（有图表）
则应拆成两道题，第二题标注 has_diagram=true 并给出图表坐标。

返回 JSON：
{
  "wrong_questions": [
    {"question_number": "1", "question_text": "完整题目文字", "has_diagram": false},
    {"question_number": "2", "question_text": "完整题目文字", "has_diagram": true, "crop": {"x1": 0.3, "y1": 0.4, "x2": 0.7, "y2": 0.55}}
  ]
}

crop 坐标说明：
- x1,y1 是图表区域左上角（0~1），x2,y2 是右下角
- 坐标要完整框住图表，适当往外扩大一点（比如上下左右各多留 5%）确保不裁切到图表内容
- 不是框整个红框区域，只框图表区域
- 如果没有图表，不要写 crop 字段
- 尽量精确但宁可多留一点！

关键要求：
- 按文字中的题号拆分，不要按红框数量
- 每道题文字完整，包括填空括号等所有符号
- 选项/子项横向排列
- 有表格、几何图形、函数图、统计图等非文字内容必须 has_diagram=true 并给 crop，用大框框住所有图
- 只提取红框范围内的题目
- 逐個检查每個红框内的每一行，不要漏掉任何题目。只输出 JSON
请用中文回复。
"""

    # OCR 模式 Prompt - 直接读取截图中的文字
    PROMPT_OCR = """你是一个文字识别助手。用户发给你一张单个题目的截图。

请做以下事情：
1. 读取截图中的所有文字内容
2. 保持文字原样输出，包括题号、数字、符号、填空括号等所有细节
3. 选择题的选项（A. / B. / C. / D.）请排列在同一行，用空格或制表符分隔
4. 不要做任何分析、解释或补充
5. 只需要输出文字本身
6. 文字中的换行保持原样

返回 JSON 格式：

```json
{
  "wrong_questions": [
    {
      "question_number": "题号（如果截图中有题号则提取，没有则用"1"）",
      "question_text": "截图中的完整文字内容"
    }
  ]
}
```

请用中文回复。"""

    def __init__(self, config: Config):
        self.cfg = config

    def analyze(self, orig_image: str,
                clean_image: Optional[str] = None,
                page_index: int = 0,
                paper_name: str = "",
                ocr_mode: bool = False,
                mark_mode: bool = False) -> AnalysisResult:
        """分析一页试卷

        Args:
            orig_image: 原卷图片路径
            clean_image: 还原卷图片路径（可选）
            page_index: 页码
            paper_name: 卷子名称
            ocr_mode: 是否使用 OCR 模式（直接读取截图文字）

        Returns:
            分析结果
        """
        result = AnalysisResult(
            paper_name=paper_name,
            page_count=1,
        )

        if mark_mode:
            prompt = self.PROMPT_MARK
            mode = "标记"
        elif ocr_mode:
            prompt = self.PROMPT_OCR
            mode = "OCR"
        elif clean_image:
            prompt = self.PROMPT_DUAL
            mode = "双图"
        else:
            prompt = self.PROMPT_SINGLE
            mode = "单图"

        try:
            raw = self._call_ai(orig_image, clean_image, prompt)
            result.raw_response = raw
            items = self._parse_response(raw, page_index)
            result.items = items
            print(f"    [AI] {mode}模式: 识别到 {len(items)} 道错题")
        except Exception as e:
            print(f"    [AI] 分析失败: {e}")
            import traceback
            traceback.print_exc()

        return result

    def _call_ai(self, orig_image: str,
                 clean_image: Optional[str],
                 prompt: str) -> str:
        """调用 AI API"""
        provider = self.cfg.ai_provider
        api_key = self.cfg.get_api_key()
        model = self.cfg.get_model()

        if not api_key:
            raise ValueError(f"[ERR] 未设置 {provider} 的 API Key")

        # 编码图片
        orig_b64, orig_mime = encode_image(
            orig_image, self.cfg.max_image_size, self.cfg.jpeg_quality
        )
        clean_b64, clean_mime = None, None
        if clean_image:
            clean_b64, clean_mime = encode_image(
                clean_image, self.cfg.max_image_size, self.cfg.jpeg_quality
            )

        if provider == "anthropic":
            return self._call_anthropic(api_key, model, prompt,
                                        orig_b64, orig_mime, clean_b64, clean_mime)
        else:
            return self._call_openai_compat(api_key, model, provider, prompt,
                                            orig_b64, orig_mime, clean_b64, clean_mime)

    def _call_openai_compat(self, api_key: str, model: str, provider: str,
                            prompt: str, orig_b64: str, orig_mime: str,
                            clean_b64: Optional[str], clean_mime: Optional[str]) -> str:
        """调用 OpenAI 兼容 API（opencode-go、Qwen、DeepSeek、OpenAI 等）"""
        from openai import OpenAI

        client = OpenAI(
            api_key=api_key,
            base_url=self.cfg.get_base_url(),
            default_headers=self.cfg.get_extra_headers() or None,
            timeout=180,
        )

        # 构建消息内容
        user_content = [
            {"type": "text", "text": "[原始答卷（有批改）]"},
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{orig_mime};base64,{orig_b64}",
                    "detail": "high",
                },
            },
        ]

        if clean_b64:
            user_content.append({"type": "text", "text": "\n\n[还原空白卷（干净版）]"})
            user_content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:{clean_mime};base64,{clean_b64}",
                    "detail": "high",
                },
            })

        # 再追加 prompt 指令
        user_content.append({"type": "text", "text": f"\n\n{prompt}"})

        response = client.chat.completions.create(
            model=model,
            max_tokens=4096,
            temperature=0.1,
            messages=[
                {"role": "system", "content": "你是一个专业的试卷分析助手。"},
                {"role": "user", "content": user_content},
            ],
            timeout=120,
        )

        return response.choices[0].message.content

    def _call_anthropic(self, api_key: str, model: str, prompt: str,
                        orig_b64: str, orig_mime: str,
                        clean_b64: Optional[str], clean_mime: Optional[str]) -> str:
        """调用 Anthropic Claude API"""
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)

        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": orig_mime,
                    "data": orig_b64,
                },
            },
        ]

        if clean_b64:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": clean_mime,
                    "data": clean_b64,
                },
            })

        content.append({"type": "text", "text": prompt})

        message = client.messages.create(
            model=model,
            max_tokens=4096,
            temperature=0.1,
            system="你是一个专业的试卷分析助手。",
            messages=[{"role": "user", "content": content}],
            timeout=120,
        )

        return message.content[0].text

    def _parse_response(self, text: str, page_index: int) -> List[MistakeItem]:
        """解析 AI 返回的 JSON"""
        # 提取 JSON 代码块
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_match = re.search(r'\{[^{}]*"wrong_questions"[^{}]*\}', text, re.DOTALL)
            if json_match:
                json_str = json_match.group()
            else:
                # 尝试提取最外层花括号
                brace_stack = []
                start = -1
                for i, c in enumerate(text):
                    if c == '{':
                        if start == -1:
                            start = i
                        brace_stack.append('{')
                    elif c == '}':
                        if brace_stack:
                            brace_stack.pop()
                        if not brace_stack and start != -1:
                            json_str = text[start:i+1]
                            break
                else:
                    print("    [WARN] 无法从AI回复中提取JSON，使用全文")
                    return []

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError:
            print(f"    [WARN] JSON解析失败，尝试修复...")
            json_str = self._fix_json(json_str)
            try:
                data = json.loads(json_str)
            except:
                print("    [WARN] JSON修复失败")
                return []

        items = []
        # 支持多种 JSON 格式：标记模式用 marked_regions，自动模式用 wrong_questions
        wrong_list = (data.get("marked_regions") or
                      data.get("wrong_questions") or
                      data.get("questions") or [])
        for item in wrong_list:
            crop = item.get("crop") or {}
            dg = item.get("crop_diagram") or {}  # 精确图表坐标
            mi = MistakeItem(
                question_number=item.get("question_number", "?"),
                question_text=item.get("question_text", item.get("content", "")),
                wrong_answer=item.get("wrong_answer", ""),
                correct_answer=item.get("correct_answer", ""),
                analysis=item.get("analysis", item.get("reason", "")),
                has_diagram=item.get("has_diagram", False),
                diagram_caption=item.get("diagram_caption", ""),
                crop_x1=crop.get("x1", 0.0),
                crop_y1=crop.get("y1", 0.0),
                crop_x2=crop.get("x2", 0.0),
                crop_y2=crop.get("y2", 0.0),
                crop_dg_x1=dg.get("x1", 0.0),
                crop_dg_y1=dg.get("y1", 0.0),
                crop_dg_x2=dg.get("x2", 0.0),
                crop_dg_y2=dg.get("y2", 0.0),
                page_index=page_index,
            )
            items.append(mi)

        return items

    def _fix_json(self, text: str) -> str:
        """尝试修复常见的 JSON 格式错误"""
        # 移除注释
        text = re.sub(r'//.*?\n', '\n', text)
        # 移除尾随逗号
        text = re.sub(r',\s*}', '}', text)
        text = re.sub(r',\s*\]', ']', text)
        return text
