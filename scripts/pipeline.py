# -*- coding: utf-8 -*-
"""
🔁 错题识别 → 整理成文档（出题可选）
==========================================================
输入：02_错题文件/<日期>/截图/ 里的图片（唯一图源）
      · 错题截图（无红框）→ 整张识别
      · 整页试卷（红框圈错题，前缀 整页_ / 手机扫描_）→ 逐红框裁剪识别
      （识别逻辑与 quick_mistakes 共用同一套：analyze_image）

输出：
  02_错题文件/<日期>/文档/错题集_HHMM.docx      ← 只有题目，打印重做
  02_错题文件/<日期>/文档/错题数据_HHMM.docx    ← 含答案 + 解析
  02_错题文件/<日期>/文档/错题数据_HHMM.json    ← 结构化数据
  03_练习题/<日期>/练习题_HHMM.docx            ← 针对性练习
  03_练习题/<日期>/练习题_HHMM_答案与解析.docx  ← 答案

用法:
  python scripts/pipeline.py                 # 处理今天（识别+出题全跑）
  python scripts/pipeline.py --date 2026-10-19
  python scripts/pipeline.py --count 6       # 出 6 道练习（默认 5）
  python scripts/pipeline.py --dry-run       # 只识别不生成文档

分阶段（供看板「每步一个按钮」用）:
  python scripts/pipeline.py --date D --stage identify   # 只识别 → 生成错题集
  python scripts/pipeline.py --date D --stage practice   # 只出题（读最新错题JSON）
"""

import os
import sys
import re
import json
import argparse
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent.parent
MISTAKE_DIR = BASE / "02_错题文件"
RAW_DIR = BASE / "01_原始素材"
PRACTICE_DIR = BASE / "03_练习题"

def _find_pandoc() -> str:
    """pandoc 可执行文件路径：依次尝试常见安装位置。"""
    import shutil as _sh
    home = Path.home()
    cands = [
        str(home / "AppData/Local/Pandoc/pandoc.exe"),
        r"C:/Program Files/Pandoc/pandoc.exe",
    ]
    try:
        for gp in (home / "AppData/Local/Microsoft/WinGet/Packages").glob("*Pandoc*/pandoc-*/pandoc.exe"):
            cands.append(str(gp))
    except OSError:
        pass
    for c in cands:
        if Path(c).exists():
            return c
    return _sh.which("pandoc") or cands[0]


PANDOC = _find_pandoc()
RED_KEEP_MIN = 0.05   # 题目区域红色像素占比低于此值 → 判定没被红圈圈住
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# ==================== AI 提示词 ====================

PROMPT_ANALYZE = r"""你是一位经验丰富的中学老师。用户给你一张试卷照片（带红色批改标记）。

任务：找出图中**被红色标记覆盖的错题**，逐题分析。

严格规则：
1. **只有落在红色圈/框/叉范围内的题目才算错题**。没有红色标记的题目一律不要输出，
   哪怕它看起来像难题、像错题。
2. **逐字抄写题干**，一个字都不能漏，特别注意容易看错的字：「负」「不」「非」「≠」「≤」「≥」
   以及上下标、分数、括号层级。「负倒数」「相反数」「绝对值」是完全不同的概念。
   题号（如「10(2)」「23(4)」）要原样抄。
3. 题干中用 LaTeX 表示数学：行内用 $...$，分式用 \frac{}{}，花括号用 \left\{ \right\}
4. 学生答案空白或没写，wrong_answer 填「不会做」；有手写答案就照抄手写内容。
5. **答案必须自己重新算一遍并验算**，不要凭印象。算完把结果代回原式检验。
6. 坐标（归一化 0~1，左上角 x1,y1，右下角 x2,y2）：
   - crop         = 整道题的包围盒（题干 + 作答区 + 图，如果有）
   - crop_diagram = **只框图形本身**（含图形旁的尺寸标注、'第X题'小字），**绝对不要**把题干文字框进去；没有图就填 null

严格返回如下 JSON（不要输出别的文字）：
```json
{
  "wrong_questions": [
    {
      "question_number": "题号，如 6 或 10(2)",
      "question_text": "完整题干（逐字，含所有关键词）",
      "wrong_answer": "学生的错误答案，或「不会做」",
      "correct_answer": "正确答案（验算过的，带 LaTeX）",
      "steps": ["解题步骤1", "解题步骤2", "解题步骤3"],
      "analysis": "错误原因分析，说清楚错在哪一步",
      "takeaway": "一句话重点思路/口诀",
      "has_diagram": false,
      "crop": {"x1": 0.05, "y1": 0.22, "x2": 0.95, "y2": 0.36},
      "crop_diagram": null
    }
  ]
}
```
只输出 JSON。"""

PROMPT_REGION = r"""你是一位经验丰富的中学老师。这张图片是试卷上**被红色批改标记圈出的区域**（已裁剪并放大）。

请把区域内所有做错的题目逐题整理出来。

严格规则：
1. 区域内出现的题目都算错题（红框就是批改标记）；一个区域含多道题就按题号拆开分别输出。
2. **逐字抄写题干**，一个字都不能漏，特别注意容易看错的字：「负」「不」「非」「≠」「≤」「≥」
   以及上下标、分数、括号层级。「负倒数」「相反数」「绝对值」是完全不同的概念。
3. 题号（如「10(2)」「23(4)」）原样抄写。
4. 数学用 LaTeX：行内 $...$，分式 \frac{}{}，花括号 \left\{ \right\}
5. 学生答案空白或没写，wrong_answer 填「不会做」；有手写答案就照抄手写内容。
6. **正确答案必须自己重新算一遍并验算**，把结果代回原式检验，不要凭印象。
7. **数字必须逐位核对**，这些极易看错：`11` vs `19`、`1` vs `7`、`6` vs `8`、`3` vs `5`、`2` vs `12`；分数要把分子分母分开读两遍再确认；小数点的位置也要确认。读不准时宁可多花时间反复看，也不要猜。
8. **题干不要重复配图内容**：如果题干里有成段复述配图/表格内容（表格各行各列、图上多个标注写成文字），
   那一段不要抄进 question_text，改成「（见下表）」/「（见下图）」；其余文字一字不漏。
9. 坐标（相对这张裁剪图，归一化 0~1）：
   - crop         = 整道题的包围盒（题干 + 作答区）
   - crop_diagram = 只框住图形/表格/几何图/统计图（没有图就填 null）

严格返回如下 JSON（不要输出别的文字）：
```json
{
  "wrong_questions": [
    {
      "question_number": "题号",
      "question_text": "完整题干（逐字）",
      "wrong_answer": "学生的错误答案，或「不会做」",
      "correct_answer": "正确答案（验算过，带 LaTeX）",
      "steps": ["解题步骤1", "解题步骤2"],
      "analysis": "错误原因分析",
      "takeaway": "一句话重点思路",
      "has_diagram": false,
      "crop": {"x1": 0.02, "y1": 0.05, "x2": 0.98, "y2": 0.6},
      "crop_diagram": null
    }
  ]
}
```
只输出 JSON。"""


PROMPT_PRACTICE = """根据下面这些学生的错题，出 {count} 道**针对性的新练习题**。

要求：
- 针对每道错题暴露的薄弱点出题，难度与原题相当或略高
- 数值参数要换掉，不能和原题一样
- 数学公式用 LaTeX：行内 $...$，分式 \\frac{}{{}}
- 必须给出正确答案和解题步骤

学生错题：
{mistakes}

严格返回 JSON：
```json
{{
  "questions": [
    {{
      "content": "题目（带 LaTeX）",
      "answer": "答案",
      "steps": ["步骤1", "步骤2"],
      "target": "针对的薄弱点"
    }}
  ]
}}
```
只输出 JSON。"""


# ==================== 工具函数 ====================

def banner(text: str):
    print()
    print("=" * 60)
    print(f"  {text}")
    print("=" * 60)


def step(n: int, total: int, text: str):
    print()
    print(f"  ┌─ 步骤 {n}/{total}: {text}")


def extract_json(text: str) -> dict:
    """从 AI 回复里抠出 JSON"""
    if not text:
        return {}
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    raw = m.group(1) if m else None
    if not raw:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e > s:
            raw = text[s:e + 1]
    if not raw:
        return {}
    for attempt in (raw, re.sub(r',\s*([}\]])', r'\1', raw)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    return {}


def salvage_objects(text: str, keys) -> list:
    """从被截断的 JSON 里抢救出完整的对象

    reasoning 模型容易把 token 花在思考上，导致 JSON 被切开。
    这里按花括号配对，把完整的对象取出来。
    """
    if not text:
        return []
    objs = []
    depth = 0
    start = -1
    in_str = False
    esc = False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    frag = text[start:i + 1]
                    try:
                        o = json.loads(re.sub(r',\s*([}\]])', r'\1', frag))
                        if isinstance(o, dict) and any(k in o for k in keys):
                            objs.append(o)
                    except json.JSONDecodeError:
                        pass
                    start = -1
    return objs


def normalize_latex(s):
    r"""统一 LaTeX 定界符：\(...\) -> $...$，\[...\] -> $$...$$

    pandoc 的 tex_math_dollars 只认 $，不认 \( \)。
    """
    if not isinstance(s, str) or not s:
        return s
    return (s.replace("\\[", "$$").replace("\\]", "$$")
             .replace("\\(", "$").replace("\\)", "$"))


def clean_qnum(v) -> str:
    """清理题号：去掉首尾标点/括号，无法识别的统一成「未标注」"""
    s = str(v or "").strip()
    s = s.strip("　 .．。、,，:：;；)）]】")
    s = s.strip("（(【[ ")
    s = s.strip("）)】] ")
    if not s or any(k in s for k in ("未显示", "未标注", "无题号", "不详",
                                     "无法识别", "未知", "?")):
        return "未标注"
    return s


def normalize_question(q: dict, text_fields=(), list_fields=()) -> dict:
    """对一条题目里的文本字段做 LaTeX 归一化"""
    qn = clean_qnum(q.get("question_number"))
    q["question_number"] = qn

    # 题干开头如果重复了题号（如「11. 计算…」），去掉，避免和序号重复
    txt = q.get("question_text") or ""
    if qn and qn != "未标注":
        pat = r"^\s*" + re.escape(qn) + r"\s*[.．、,，:：]?\s*"
        new_txt = re.sub(pat, "", txt, count=1)
        if new_txt.strip():
            txt = new_txt
    q["question_text"] = txt
    for k in text_fields:
        if k in q:
            q[k] = normalize_latex(q[k])
    for k in list_fields:
        if isinstance(q.get(k), list):
            q[k] = [normalize_latex(x) for x in q[k]]
    return q


def md2docx(md_path: Path, docx_path: Path) -> bool:
    if not Path(PANDOC).exists():
        print(f"    ⚠️ 找不到 pandoc，只生成 md")
        return False
    import subprocess
    import time as _t
    last = ""
    for attempt in range(3):          # 偶发失败（文件刚写完/被杀软扫）重试几次
        r = subprocess.run(
            [PANDOC, md_path.name, "-o", docx_path.name,
             "--from", "markdown+tex_math_dollars", "--to", "docx", "--mathml"],
            cwd=str(md_path.parent),      # 关键：图片相对路径以 md 所在目录为基准
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        try:
            ok = (r.returncode == 0 and Path(docx_path).exists()
                  and Path(docx_path).stat().st_size > 0)
        except OSError:
            ok = False
        if ok:
            return True
        last = (r.stderr or r.stdout or "")
        _t.sleep(0.8)
    print(f"    ⚠️ docx 转换失败（已重试 3 次）: {last[:300]}")
    return False


# ==================== 主流程 ====================

def find_images(date_str: str, max_images: int = 0):
    """找某天待识别的图片 —— 只看 `02_错题文件/<日期>/截图/`

    图有两种，不用先分类（识别时自动判断）：
      · 整页试卷（红框圈出错题） → 逐红框裁剪识别
      · 裁好的错题截图            → 整张识别

    已识别过（_quick_state.json 里有记录）的图自动跳过，避免重复识别。
    """
    imgs = []
    snap_dir = MISTAKE_DIR / date_str / "截图"
    try:
        import quick_mistakes as _QM
        q_state = _QM.load_state(date_str)
    except Exception:
        q_state = {}
    if snap_dir.is_dir():
        for f in sorted(snap_dir.iterdir()):
            if not (f.is_file() and f.suffix.lower() in IMAGE_EXTS):
                continue
            if f.name in q_state:
                continue          # 归 worker 管（已识别/识别中/失败）
            imgs.append(f)

    if max_images:
        imgs = imgs[:max_images]
    return imgs, "错题截图/红框图"


# 题干里出现这些词，说明这道题依赖配图
FIGURE_HINTS = ("如图", "右图", "左图", "下图", "上图", "图所示", "如图所",
                "图形", "图示", "见图", "图中有", "图中")


def needs_figure(q: dict) -> bool:
    """只有题干提到「图」的题才需要截配图

    优先看 AI 的 has_diagram，其次看题干关键词——
    避免给纯计算题也塞一张图。
    """
    if q.get("has_diagram"):
        return True
    txt = str(q.get("question_text") or "")
    return any(k in txt for k in FIGURE_HINTS)


def _red_regions(img_path: Path):
    """用工具里的 OpenCV 检测红框（返回归一化坐标列表）"""
    try:
        import sys as _sys
        tool_dir = BASE / "错题整理工具"
        if str(tool_dir) not in _sys.path:
            _sys.path.insert(0, str(tool_dir))
        from scripts.mistake_collector.ocr_vision import detect_red_regions
        # OpenCV 在 Windows 上读不了中文路径 → 先复制到临时 ASCII 路径
        import shutil, tempfile
        tmp = Path(tempfile.gettempdir()) / f"_red_{abs(hash(str(img_path))) % 10**8}.jpg"
        shutil.copy(src=img_path, dst=tmp)
        try:
            regions = detect_red_regions(str(tmp))
        finally:
            tmp.unlink(missing_ok=True)
        return regions
    except Exception:
        return []


def _crop_in_red(crop: dict, regions, min_ratio: float = 0.35) -> bool:
    """判断题目区域是否命中某个红框

    任一成立即算命中：
      1) 红框 ≥35% 面积在题目区域内（红框画在这题上）
      2) 题目 ≥50% 面积在红框内（一个大红框圈了多道题）
      3) 红框中心落在题目区域内
    """
    if not regions:
        return True
    try:
        cx1, cy1 = float(crop.get("x1", 0)), float(crop.get("y1", 0))
        cx2, cy2 = float(crop.get("x2", 0)), float(crop.get("y2", 0))
    except (TypeError, ValueError):
        return True
    if cx2 - cx1 <= 0 or cy2 - cy1 <= 0:
        return True
    for r in regions:
        # 交集
        ix1, iy1 = max(cx1, r["x1"]), max(cy1, r["y1"])
        ix2, iy2 = min(cx2, r["x2"]), min(cy2, r["y2"])
        if ix2 > ix1 and iy2 > iy1:
            inter = (ix2 - ix1) * (iy2 - iy1)
            r_area = max((r["x2"] - r["x1"]) * (r["y2"] - r["y1"]), 1e-9)
            c_area = max((cx2 - cx1) * (cy2 - cy1), 1e-9)
            # 红框大部分落在题目内（红框画在这题上）
            if inter / r_area >= min_ratio:
                return True
            # 题目大部分落在红框内（一个大红框圈了多道题）
            if inter / c_area >= 0.5:
                return True
        # 红框中心在题目区域内
        rcx, rcy = (r["x1"] + r["x2"]) / 2, (r["y1"] + r["y2"]) / 2
        if cx1 <= rcx <= cx2 and cy1 <= rcy <= cy2:
            return True
    return False


def _tool_image_processor(out_dir: Path):
    """复用「错题整理工具」里调好的 ImageProcessor（左右30%膨胀/上下20%/5%上移）"""
    import sys as _sys
    tool_dir = BASE / "错题整理工具"
    if str(tool_dir) not in _sys.path:
        _sys.path.insert(0, str(tool_dir))
    from scripts.mistake_collector.image_processor import ImageProcessor
    return ImageProcessor(str(out_dir))


def _to_mistake_item(q: dict, page_index: int = 0):
    """把 dict 转成工具里的 MistakeItem，便于直接调用它的裁剪逻辑"""
    import sys as _sys
    tool_dir = BASE / "错题整理工具"
    if str(tool_dir) not in _sys.path:
        _sys.path.insert(0, str(tool_dir))
    from scripts.mistake_collector.ai_analyzer import MistakeItem

    crop = q.get("crop") or {}
    dg = q.get("crop_diagram") or {}
    return MistakeItem(
        question_number=str(q.get("question_number", "")),
        question_text=q.get("question_text", ""),
        has_diagram=bool(q.get("has_diagram")),
        crop_x1=float(crop.get("x1", 0) or 0),
        crop_y1=float(crop.get("y1", 0) or 0),
        crop_x2=float(crop.get("x2", 0) or 0),
        crop_y2=float(crop.get("y2", 0) or 0),
        crop_dg_x1=float(dg.get("x1", 0) or 0),
        crop_dg_y1=float(dg.get("y1", 0) or 0),
        crop_dg_x2=float(dg.get("x2", 0) or 0),
        crop_dg_y2=float(dg.get("y2", 0) or 0),
        page_index=page_index,
    )


def _box_union(a: dict, b: dict):
    """两个归一化框求并集；任一无效则返回另一个"""
    def ok(x):
        return isinstance(x, dict) and all(
            k in x for k in ("x1", "y1", "x2", "y2")) and \
            float(x["x2"]) - float(x["x1"]) > 0.01 and \
            float(x["y2"]) - float(x["y1"]) > 0.005

    if ok(a) and ok(b):
        return {"x1": min(float(a["x1"]), float(b["x1"])),
                "y1": min(float(a["y1"]), float(b["y1"])),
                "x2": max(float(a["x2"]), float(b["x2"])),
                "y2": max(float(a["y2"]), float(b["y2"]))}
    if ok(a):
        return a
    if ok(b):
        return b
    return None


# ================================================================
#  配图裁剪边距校准（2026-12-14 基于 14 条 Word 手工修正实测）
# ================================================================
# 旧值 pad=0.05 是四边等量「往外加」，方向与用户实际动作相反。
# 从历史 docx 的 <a:srcRect> 反推用户真实手工调整量（13 条有效裁剪）：
#     l 中位  5.9%   t 中位 10.9%   r 中位 6.1%   b 中位 16.2%
# 用户几乎总在「往里收」，上下方向收得最多——即 AI 的 crop_diagram
# 上边界偏上、下边界偏下，框进了题干文字/下一题。
#
# 关键教训：内收量必须是【相对于框尺寸的比例】，不能用固定值。
# 实测反例：题13 框高仅 0.100，若固定收 0.035，只剩 30% 几乎切没；
# 改按比例收 12% 则稳定保留 76%，小框不会崩。
#
# 配置含义（比例，相对于该方向框长；正=外扩，负=内收）：
#   - 上/下内收，抵消 AI 的上下溢出
#   - 左/右略外扩，避免切掉图形侧边的尺寸标注
# 想再调只改这张表；环境变量 PI_CROP_PAD 可临时覆盖为四边统一“绝对值”。
CROP_PAD_RATIO = {
    "l": +0.02,   # 外扩 2%（相对于框宽）
    "t": -0.12,   # 内收 12%（相对于框高）
    "r": +0.02,
    "b": -0.14,   # 内收 14%（实测下边溢出比上边多）
}
# 夹紧范围：防止比例边距过大/过小
_PAD_MIN, _PAD_MAX = -0.20, 0.10


def _crop_pads(x1: float, y1: float, x2: float, y2: float) -> dict:
    """按框尺寸计算本题四边边距（归一化绝对值）

    PI_CROP_PAD 可用统一直值覆盖（如 0.05 恢复旧行为，0 表示不调整）。
    """
    override = os.environ.get("PI_CROP_PAD", "").strip()
    if override:
        try:
            v = float(override)
            return {"l": v, "t": v, "r": v, "b": v}
        except ValueError:
            pass
    w, h = (x2 - x1), (y2 - y1)

    def clamp(r: float) -> float:
        return max(_PAD_MIN, min(_PAD_MAX, r))

    return {
        "l": clamp(CROP_PAD_RATIO["l"]) * w,
        "t": clamp(CROP_PAD_RATIO["t"]) * h,
        "r": clamp(CROP_PAD_RATIO["r"]) * w,
        "b": clamp(CROP_PAD_RATIO["b"]) * h,
    }


def _edge_ink(gray_img, box, band: float = 0.025):
    """裁剪框四条边带上有没有墨迹（= 字/线被切断了）→ (top, bottom, left, right)"""
    import numpy as np

    W, H = gray_img.size
    x1, y1, x2, y2 = box
    px1, py1 = int(max(0, x1) * W), int(max(0, y1) * H)
    px2, py2 = int(min(1, x2) * W), int(min(1, y2) * H)
    if px2 - px1 < 10 or py2 - py1 < 10:
        return (False, False, False, False)
    a = np.asarray(gray_img.crop((px1, py1, px2, py2))).astype(int)
    h, w = a.shape
    bx, by = max(2, int(w * band)), max(2, int(h * band))
    dark = a < 165
    top = int(dark[:by, :].sum()) >= 4
    bottom = int(dark[-by:, :].sum()) >= 4
    left = int(dark[:, :bx].sum()) >= 4
    right = int(dark[:, -bx:].sum()) >= 4
    return (top, bottom, left, right)


def _expand_box_to_fit(src_img: Path, box, max_iter: int = 4):
    """裁剪框边缘压着墨迹（配图被切断）→ 往外扩，直到边上干净（最多 4 次）

    保证配图的字母标注 / 线条不会被裁掉（第 10 题正方体被切 1/3、第 13 题缺字母就是这个原因）。
    """
    from PIL import Image

    try:
        gray = Image.open(src_img).convert("L")
    except Exception:
        return box
    cx1, cy1, cx2, cy2 = box
    for _ in range(max_iter):
        top, bottom, left, right = _edge_ink(gray, (cx1, cy1, cx2, cy2))
        if not (top or bottom or left or right):
            break
        w, h = cx2 - cx1, cy2 - cy1
        moved = False
        if left and cx1 > 0.005:
            cx1 = max(0.0, cx1 - w * 0.06); moved = True
        if right and cx2 < 0.995:
            cx2 = min(1.0, cx2 + w * 0.06); moved = True
        if top and cy1 > 0.005:
            cy1 = max(0.0, cy1 - h * 0.10); moved = True
        if bottom and cy2 < 0.995:
            cy2 = min(1.0, cy2 + h * 0.10); moved = True
        if not moved:
            break
    return (cx1, cy1, cx2, cy2)


def crop_question(src_img: Path, q: dict, out_dir: Path, tag: str, seq: int = 0,
                  mode: str = "shot") -> str:
    """裁剪本题配图：只裁图形本身（含尺寸标注/题号小字），不含题干文字

    判据：AI 的 crop_diagram 坐标。坐标无效时宁可不出图。

    mode（2026-12-29 新）：
      shot   —— 从整张截图 / 整页上裁：**不外收不内收**（旧的「内收 12~14%」会把配图上下切掉，
                第 10 题正方体被切 1/3、第 13 题被切掉字母就是这个原因）；
                改为先外扩 3%/6%，再「边缘有墨自动扩边」直到边上干净，保证图完整。
      region —— 从红框区域图上裁：沿用原来的比例边距（用户已按这套手工校准过）。
    """
    if not needs_figure(q):
        return ""
    dg = q.get("crop_diagram") or {}
    try:
        x1, y1 = float(dg.get("x1", -1)), float(dg.get("y1", -1))
        x2, y2 = float(dg.get("x2", -1)), float(dg.get("y2", -1))
    except (TypeError, ValueError):
        return ""
    if not (0 <= x1 < x2 <= 1.05 and 0 <= y1 < y2 <= 1.05):
        return ""

    from PIL import Image
    im = Image.open(src_img)
    W, H = im.size
    if mode == "shot":
        # 截图/整页：向外扩一点，再自动扩边到「边上没有墨迹」为止（保证配图完整）
        bw, bh = x2 - x1, y2 - y1
        cx1 = max(0.0, x1 - bw * 0.03)
        cx2 = min(1.0, x2 + bw * 0.03)
        cy1 = max(0.0, y1 - bh * 0.06)
        cy2 = min(1.0, y2 + bh * 0.06)
        cx1, cy1, cx2, cy2 = _expand_box_to_fit(src_img, (cx1, cy1, cx2, cy2), max_iter=2)
        # 最后再留一点白边（重绘/排版都有呼吸感）
        w2, h2 = cx2 - cx1, cy2 - cy1
        cx1, cx2 = max(0.0, cx1 - w2 * 0.02), min(1.0, cx2 + w2 * 0.02)
        cy1, cy2 = max(0.0, cy1 - h2 * 0.04), min(1.0, cy2 + h2 * 0.04)
    else:
        pads = _crop_pads(x1, y1, x2, y2)
        # 内收后不得小于原始框的 50%（安全红线：图必须完整包含图形）
        min_w, min_h = (x2 - x1) * 0.5, (y2 - y1) * 0.5
        cx1 = max(0.0, x1 - pads["l"])
        cy1 = max(0.0, y1 - pads["t"])
        cx2 = min(1.0, x2 + pads["r"])
        cy2 = min(1.0, y2 + pads["b"])
        if cx2 - cx1 < min_w:
            mid = (cx1 + cx2) / 2
            cx1, cx2 = max(0.0, mid - min_w / 2), min(1.0, mid + min_w / 2)
        if cy2 - cy1 < min_h:
            mid = (cy1 + cy2) / 2
            cy1, cy2 = max(0.0, mid - min_h / 2), min(1.0, mid + min_h / 2)
        cx1, cy1, cx2, cy2 = _expand_box_to_fit(src_img, (cx1, cy1, cx2, cy2), max_iter=2)
    box = (cx1 * W, cy1 * H, cx2 * W, cy2 * H)
    piece = im.crop(tuple(int(v) for v in box))
    if piece.width < 60 or piece.height < 40:
        return ""

    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{tag}_q{seq:02d}_图.png"
    dst = out_dir / name
    piece.convert("RGB").save(dst, "PNG")
    # 试卷还原：去红笔 + 漂白底 + 提对比（原图备份为 *_raw.png）
    try:
        import shutil as _sh
        raw = dst.with_name(dst.stem + "_raw" + dst.suffix)
        if not raw.exists():
            _sh.copy2(dst, raw)
        import paper_restore as _PR
        _PR.restore_file(dst, dst)
    except Exception:
        pass
    return f"插图/{name}"


def _fallback_crop(src_img: Path, crop: dict, out_dir: Path, tag: str) -> str:
    """题目区域兜底裁剪（pipeline 自己的简单实现）"""
    try:
        x1, y1, x2, y2 = (float(crop.get(k, 0) or 0) for k in ("x1", "y1", "x2", "y2"))
        if not (x2 - x1 > 0.02 and y2 - y1 > 0.01):
            return ""
        from PIL import Image
        im = Image.open(src_img)
        W, H = im.size
        pad_x, pad_y = 0.01, 0.008
        box = (max(0, x1 - pad_x) * W, max(0, y1 - pad_y) * H,
               min(1, x2 + pad_x) * W, min(1, y2 + pad_y) * H)
        piece = im.crop(tuple(int(v) for v in box))
        if piece.width < 60 or piece.height < 30:
            return ""
        out_dir.mkdir(parents=True, exist_ok=True)
        name = f"{tag}.jpg"
        piece.convert("RGB").save(out_dir / name, "JPEG", quality=90)
        return f"插图/{name}"
    except Exception:
        return ""


def crop_region(src_img: Path, box: dict, out_path: Path, pad: float = 0.015) -> Path:
    """按红框坐标从原图裁剪（外扩一点），过窄的自动放大，返回裁剪图路径"""
    from PIL import Image

    im = Image.open(src_img)
    W, H = im.size
    x1 = max(0.0, float(box.get("x1", 0)) - pad)
    y1 = max(0.0, float(box.get("y1", 0)) - pad)
    x2 = min(1.0, float(box.get("x2", 0)) + pad)
    y2 = min(1.0, float(box.get("y2", 0)) + pad)
    piece = im.crop((int(x1 * W), int(y1 * H), int(x2 * W), int(y2 * H)))

    # 放大到足够宽，让小字号、分数、上下标都清晰可辨
    if piece.width < 1400:
        ratio = 1400 / max(piece.width, 1)
        piece = piece.resize(
            (int(piece.width * ratio), int(piece.height * ratio)), Image.LANCZOS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    piece.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def _analyze_one_image(client, model, img_path: Path, prompt: str) -> list:
    """单张图 → 题目列表（含 reasoning 空回复自动加大 token 重试）

    临时文件必须线程/进程唯一：之前写死成 BASE/_tmp_ai.jpg，后台识图 worker 与
    流水线同时跑时会把别人的图发出去（串题）或者删掉正在读的文件。
    """
    import base64
    import tempfile
    import uuid
    from PIL import Image

    im = Image.open(img_path)
    im.thumbnail((2000, 2000))
    tmp = Path(tempfile.gettempdir()) / f"_ll_ai_{os.getpid()}_{uuid.uuid4().hex[:8]}.jpg"
    try:
        im.save(tmp, "JPEG", quality=90)
        b64 = base64.b64encode(tmp.read_bytes()).decode()
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass

    content = ""
    for max_tok in (24000, 32000):
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}],
            max_tokens=max_tok,
            temperature=0.2,
        )
        content = resp.choices[0].message.content or ""
        if content.strip():
            break

    data = extract_json(content)
    qs = data.get("wrong_questions") or data.get("questions") or []
    if not qs:
        qs = salvage_objects(content, ("question_text", "question_number"))
    return qs


def _red_ratio(img_path: Path, box: dict, expand: float = 0.03) -> float:
    """某区域内的红色像素占比（%）

    注意：box 坐标是相对 img_path 这张图的（红框裁剪图）。
    """
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(img_path).convert("RGB")
        W, H = im.size
        x1 = max(0.0, float(box.get("x1", 0)) - expand) * W
        y1 = max(0.0, float(box.get("y1", 0)) - expand) * H
        x2 = min(1.0, float(box.get("x2", 0)) + expand) * W
        y2 = min(1.0, float(box.get("y2", 0)) + expand) * H
        if x2 - x1 < 5 or y2 - y1 < 5:
            return 0.0
        arr = np.array(im.crop((int(x1), int(y1), int(x2), int(y2))))
        r = arr[:, :, 0].astype(int)
        g = arr[:, :, 1].astype(int)
        b = arr[:, :, 2].astype(int)
        mask = (r > 110) & (r - g > 45) & (r - b > 45)
        return float(mask.sum()) / mask.size * 100
    except Exception:
        return -1.0


def _text_key(q: dict) -> str:
    """题干归一化成比较用的键（去空白/公式符号）"""
    s = str(q.get("question_text") or "")
    return re.sub(r"[\s$\{}()（）,，.。、_·]", "", s)[:36]


def dedupe_mistakes(mistakes: list) -> list:
    """跨红框去重：同一道题被多个红框识别到只保留第一条"""
    import difflib

    out = []
    keys = []
    for q in mistakes:
        k = _text_key(q)
        dup = False
        if len(k) >= 12:
            for existing in keys:
                if k[:22] == existing[:22] or                         difflib.SequenceMatcher(None, k, existing).ratio() >= 0.86:
                    dup = True
                    break
        if dup:
            print(f"      [跨框去重 题{q.get('question_number')}]")
            continue
        out.append(q)
        keys.append(k)
    return out


def analyze_images(images, source_label, client, model, img_out_dir=None, date: str = "") -> list:
    """逐张识别（**统一入口**）：有红框 → 逐红框裁剪识别；没红框 → 整张当错题截图

    真正的单图逻辑在 quick_mistakes.analyze_image，和后台 worker / 看板按钮
    用的是同一套，保证三个入口行为完全一致。
    """
    import quick_mistakes as QM

    if not date:
        for p in images or []:
            for anc in (p.parent, p.parent.parent, p.parent.parent.parent):
                if re.match(r"^\d{4}-\d{2}-\d{2}$", anc.name):
                    date = anc.name
                    break
            if date:
                break

    mistakes = []
    for i, img in enumerate(images, 1):
        print(f"    [{i}/{len(images)}] {img.name} ...", end="", flush=True)
        try:
            qs, mode = QM.analyze_image(client, model, img, date)
            tag = "红框" if mode == "redbox" else "整张截图"
            print(f" [{tag}] → {len(qs)} 道", flush=True)
            mistakes.extend(qs)
        except Exception as e:
            print(f" 失败: {type(e).__name__}: {str(e)[:80]}")

    before = len(mistakes)
    mistakes = dedupe_mistakes(mistakes)
    if len(mistakes) != before:
        print(f"    🧹 去重 {before - len(mistakes)} 条重复")

    # 按 来源图 → 红框序号 → 题区域纵向位置 排序，和卷面顺序一致
    def _sort_key(q):
        crop = q.get("_crop") or q.get("crop") or {}
        return (str(q.get("_source_image", "")),
                int(q.get("_region") or 0),
                float(crop.get("y1", 0) if isinstance(crop, dict) else 0))

    mistakes.sort(key=_sort_key)
    return mistakes


def _repair_latex_escapes(v):
    """修复 JSON 里被误当转义的 LaTeX 命令

    JSON 里要写双反斜杠才是字面的 frac 命令；只写单反斜杠时，
    反斜杠 f 会被 JSON 解析成换页符（0x0C），导致 frac 变成 rac。
    这里把残留的控制字符还原成对应的 LaTeX 命令。
    """
    if not isinstance(v, str):
        return v
    bslash = chr(92)                 # 反斜杠字符
    # 单反斜杠被 JSON 当转义时产生的控制字符 → 还原成 LaTeX 命令
    table = {
        chr(12): 'f',   # \f  \frac
        chr(8): 'b',    # \b  \begin
        chr(13): 'r',   # \r  \right
        chr(9): 't',    # \t  \times
        chr(11): 'v',   # \v
        chr(7): 'a',    # \a  \approx / \alpha
        chr(0): '0',    # \0
    }
    for ch, letter in table.items():
        v = v.replace(ch, bslash + letter)
    return v

def merge_with_existing(date_str: str, new_mistakes: list) -> list:
    """把本次识别的错题**并入**该日期已有的错题

    保留：之前「错题截图直入」的题、用户手改过的内容。
    去重靠题干归一化（dedupe_mistakes），重复跑不会越并越多。
    读不了已有 JSON 时直接抛异常——绝不拿“空”去覆盖（那会把错题集清空）。
    """
    try:
        import quick_mistakes as QM
    except Exception:
        return new_mistakes
    existing = QM.load_latest_questions(date_str, strict=True)
    if not existing:
        return new_mistakes
    merged = dedupe_mistakes(list(existing) + list(new_mistakes))
    added = max(0, len(merged) - len(existing))
    print(f"    合并已有错题：{len(existing)} 道 + 本次 {len(new_mistakes)} 道"
          f" → {len(merged)} 道（新增 {added}）")
    return merged


def apply_corrections(mistakes: list, date_str: str) -> list:
    """应用人工更正文件：02_错题文件/<日期>/更正.json

    格式（按题号匹配）：
      {
        "10(2)": {"question_text": "解方程：$-3.625+x=-\frac{11}{4}$",
                  "correct_answer": "$x=\frac{7}{8}$"},
        "23(4)": {"_drop": true}
      }
    改完文件重跑（可配 --from-json）即可，不用重新识别。
    """
    path = MISTAKE_DIR / date_str / "更正.json"
    if not path.exists():
        return mistakes
    try:
        fixes = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"    ⚠️ 更正文件读取失败: {e}")
        return mistakes
    if not isinstance(fixes, dict):
        return mistakes

    # 按题干内容剔除（比题号可靠：同题号多题时不会误伤）
    drop_contain = [_repair_latex_escapes(str(x))
                    for x in (fixes.get("_drop_contain") or []) if str(x).strip()]
    if drop_contain:
        before = len(mistakes)
        kept = []
        for q in mistakes:
            txt = str(q.get("question_text") or "")
            hit = next((k for k in drop_contain if k in txt), None)
            if hit:
                print(f"    ✂️ 按内容剔除（含「{hit}」）：题{q.get('question_number')}")
            else:
                kept.append(q)
        mistakes = kept
        if len(mistakes) != before:
            print(f"    🧹 内容剔除 {before - len(mistakes)} 道")

    # 按题干内容修改（与顺序/题号无关，多页批量跑时最稳）
    fix_contain = fixes.get("_fix_contain") or {}
    if isinstance(fix_contain, dict):
        for q in mistakes:
            txt = str(q.get("question_text") or "")
            for needle, patch in fix_contain.items():
                if not str(needle).strip() or not isinstance(patch, dict):
                    continue
                if _repair_latex_escapes(str(needle)) in txt:
                    for k, v in patch.items():
                        if k.startswith("_"):
                            continue
                        q[k] = ([_repair_latex_escapes(x) for x in v]
                                if isinstance(v, list) else _repair_latex_escapes(v))
                    print(f"    ✏️ 按内容修改（含「{needle}」）：题{q.get('question_number')}")

    out = []
    used = set()
    for idx, q in enumerate(mistakes, 1):
        qnum = str(q.get("question_number", "")).strip()
        # 支持两种键：题号（如 "10(2)"）或序号（如 "#1" 表示第1道）
        fix = fixes.get(qnum) or fixes.get(f"#{idx}")
        key = qnum if fixes.get(qnum) else (f"#{idx}" if fixes.get(f"#{idx}") else "")
        if not fix:
            out.append(q)
            continue
        used.add(key)
        if fix.get("_drop"):
            print(f"    ✂️ 按更正文件剔除第 {idx} 道（题号 {qnum}）")
            continue
        for k, v in fix.items():
            if k == "_drop":
                continue
            if isinstance(v, list):
                q[k] = [_repair_latex_escapes(x) for x in v]
            else:
                q[k] = _repair_latex_escapes(v)
        print(f"    ✏️ 按更正文件修改第 {idx} 道（题号 {qnum}）: {', '.join(k for k in fix if k != '_drop')}")
        out.append(q)

    unused = {k for k in set(fixes) - used if not str(k).startswith("_")}
    if unused:
        print(f"    ⚠️ 更正文件里这些题号没匹配到: {', '.join(sorted(unused))}")
    return out


def _write_atomic(path: Path, text: str) -> None:
    """原子写文本文件（避免看板/出题/识图 worker 读到半写文件）"""
    import time as _time
    tmp = path.with_suffix(path.suffix + ".tmp")
    for attempt in range(4):
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
            return
        except OSError:
            if attempt == 3:
                raise
            _time.sleep(0.06)


_OPT_RE = re.compile(r"(?:^|[\s\u3000（(])([ABCD])[.．、]")
_BLANK_RE = re.compile(r"_{2,}|＿{2,}|\\underline")
_ASK_RE = re.compile(r"画图|画出|作图|证明|说明理由|解答|求值|计算|解方程|解不等式|化简")
_SUBQ_RE = re.compile(r"[（(]\s*1\s*[）)]|①")


def question_kind(q: dict) -> str:
    r"""题目类型 → 决定错题集里要不要留作答空行

      choice  选择题（有 A./B./C./D. 选项）→ 不留空行
      blank   填空题（有 ____ / \underline）→ 不留空行
      work    计算题 / 应用题 / 解答题     → 留空行（书写空间）
    """
    t = str(q.get("question_text") or "")
    if len(set(_OPT_RE.findall(t))) >= 2:
        return "choice"
    if _ASK_RE.search(t) or _SUBQ_RE.search(t):
        return "work"
    if _BLANK_RE.search(t):
        return "blank"
    return "work"


_SPACE_LINES = {"choice": 0, "blank": 0, "work": 5}


def write_mistake_docs(mistakes, out_dir: Path, ts: str) -> dict:
    """生成错题集（只题目）+ 错题数据（含解析）+ JSON"""
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # ---- 错题集：只有题目，打印重做用 ----
    # 标题压成一行（省空间）；选择/填空不留空行，计算/应用留 5 行书写空间
    lines = [f"# 错题集（重做练习）　生成时间: {now}　共 {len(mistakes)} 道题", ""]
    last_img = None
    for i, q in enumerate(mistakes, 1):
        src_img = q.get("_source_image", "") or "—"
        if src_img != last_img:
            lines.append(f"**📷 来源图片：{src_img}**")
            lines.append("")
            last_img = src_img
        flag = " ⚠️待核对" if q.get("_red_check") == "suspect" else ""
        qtext = (q.get("question_text") or "").strip()
        # 题号与原文同一行（用户要求：不换行）
        lines.append(f"**{i}、**{flag}{qtext}")
        lines.append("")
        crop_img = q.get("_crop_image")
        diag_img = q.get("_diagram_image")
        # 错题集（重做卷）只印配图：
        #   · 截图题（_shot_image）：整张截图含手写答案，不印；只印裁好的配图 _diagram_image
        #   · 红框题：_crop_image 本身就是按 crop_diagram 裁的图，直接印
        if diag_img:
            lines.append(f"![]({diag_img})")
            lines.append("")
        elif crop_img and not q.get("_shot_image"):
            lines.append(f"![]({crop_img})")
            lines.append("")
        # 书写空间：只有计算题 / 应用题 / 解答题才留空行
        # （每条空行之间要有空 md 行，不然 pandoc 会把它们合并成一段）
        for _ in range(_SPACE_LINES.get(question_kind(q), 0)):
            lines.append("　")
            lines.append("")
        lines.append("")
    md_set = out_dir / f"错题集_{ts}.md"
    _write_atomic(md_set, "\n".join(lines))
    docx_set = out_dir / f"错题集_{ts}.docx"
    md2docx(md_set, docx_set)

    # ---- 错题数据：含答案 + 解析 ----
    lines = [f"# 错题数据（含解析）", "", f"生成时间: {now}", "", "---", ""]
    last_img = None
    for i, q in enumerate(mistakes, 1):
        src_img = q.get("_source_image", "") or "—"
        flag = " ⚠️**待核对：该题位置未落在红框内**" if q.get("_red_check") == "suspect" else ""
        if src_img != last_img:
            lines.append(f"**【来源图片】** `{src_img}`")
            lines.append("")
            last_img = src_img
        lines.append(f"## 第 {i} 题{flag}")
        lines.append("")
        crop_img = q.get("_crop_image")
        if crop_img:
            lines.append(f"![题目原图]({crop_img})")
            lines.append("")
        if q.get("_diagram_image") and q.get("_diagram_image") != crop_img:
            lines.append(f"![配图]({q['_diagram_image']})")
            lines.append("")
        lines.append(f"**【题目】**{(q.get('question_text') or '').strip()}")
        lines.append("")
        lines.append("**【我的答案】**")
        lines.append("")
        lines.append(q.get("wrong_answer", "") or "不会做")
        lines.append("")
        lines.append("**【正确答案】**")
        lines.append("")
        lines.append(q.get("correct_answer", ""))
        lines.append("")
        steps = q.get("steps") or []
        if steps:
            lines.append("**【解题步骤】**")
            lines.append("")
            for k, s in enumerate(steps, 1):
                lines.append(f"{k}. {s}")
            lines.append("")
        lines.append("**【错因分析】**")
        lines.append("")
        lines.append(q.get("analysis", ""))
        lines.append("")
        if q.get("takeaway"):
            lines.append("**【重点思路】**")
            lines.append("")
            lines.append(q["takeaway"])
            lines.append("")
        lines.append("---")
        lines.append("")
    md_data = out_dir / f"错题数据_{ts}.md"
    _write_atomic(md_data, "\n".join(lines))
    docx_data = out_dir / f"错题数据_{ts}.docx"
    md2docx(md_data, docx_data)

    # ---- JSON ----
    payload = {
        "generated_at": now,
        "total_questions": len(mistakes),
        "questions": mistakes,
    }
    json_path = out_dir / f"错题数据_{ts}.json"
    _write_atomic(json_path, json.dumps(payload, ensure_ascii=False, indent=2))

    return {"set_md": md_set, "set_docx": docx_set,
            "data_md": md_data, "data_docx": docx_data, "json": json_path}


def generate_practice(mistakes, count, client, model) -> list:
    """基于真实错题出练习题"""
    brief = []
    for i, q in enumerate(mistakes, 1):
        brief.append(
            f"{i}. 题目：{q.get('question_text', '')[:200]}\n"
            f"   学生错误：{q.get('wrong_answer', '')}\n"
            f"   错因：{q.get('analysis', '')[:150]}"
        )
    # 注意：提示词里含 LaTeX 的 {} ，不能用 str.format（会当成占位符）
    prompt = (PROMPT_PRACTICE
              .replace("{count}", str(count))
              .replace("{mistakes}", "\n".join(brief)))

    # reasoning 模型会花大量 token 思考，给足余量
    for max_tok in (16000, 24000):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=max_tok,
                temperature=0.7,
            )
        except Exception as e:
            print(f"    ⚠️ 出题请求失败: {type(e).__name__}: {str(e)[:100]}")
            return []

        content = resp.choices[0].message.content or ""
        data = extract_json(content)
        qs = data.get("questions") or []
        if qs:
            return [normalize_question(q,
                                       text_fields=("content", "answer", "target"),
                                       list_fields=("steps",)) for q in qs]

        # JSON 被截断 → 抢救完整对象
        saved = salvage_objects(content, ("content", "answer"))
        if saved:
            print(f"    （JSON 被截断，已抢救 {len(saved)} 道）")
            return [normalize_question(q,
                                       text_fields=("content", "answer", "target"),
                                       list_fields=("steps",)) for q in saved]

        fr = resp.choices[0].finish_reason
        print(f"    …第 1 次未拿到可用 JSON（finish={fr}，{len(content)} 字符），加大 token 重试")

    return []


def write_practice_docs(questions, out_dir: Path, ts: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 练习题
    lines = [f"# 针对性练习题", "", f"生成时间: {now}", "",
             f"共 {len(questions)} 道", "", "---", ""]
    for i, q in enumerate(questions, 1):
        lines.append(f"**{i}、**")
        lines.append("")
        lines.append(q.get("content", ""))
        lines.append("")
        lines.append("　")
        lines.append("　")
        lines.append("")
    md_p = out_dir / f"练习题_{ts}.md"
    md_p.write_text("\n".join(lines), encoding="utf-8")
    docx_p = out_dir / f"练习题_{ts}.docx"
    md2docx(md_p, docx_p)

    # 答案与解析
    lines = [f"# 练习题答案与解析", "", f"生成时间: {now}", "", "---", ""]
    ans_dir = out_dir / "答题记录"
    ans_dir.mkdir(exist_ok=True)
    answer_map = {}
    for i, q in enumerate(questions, 1):
        target = q.get("target", "")
        lines.append(f"## 第 {i} 题" + (f"〔{target}〕" if target else ""))
        lines.append("")
        lines.append("**【题目】**")
        lines.append("")
        lines.append(q.get("content", ""))
        lines.append("")
        lines.append(f"**【答案】** {q.get('answer', '')}")
        lines.append("")
        steps = q.get("steps") or []
        if steps:
            lines.append("**【解题步骤】**")
            lines.append("")
            for k, s in enumerate(steps, 1):
                lines.append(f"{k}. {s}")
            lines.append("")
        lines.append("---")
        lines.append("")
        answer_map[f"第{i}题"] = {
            "content": q.get("content", ""),
            "answer": q.get("answer", ""),
            "steps": steps,
            "target": target,
        }

    md_a = out_dir / f"练习题_{ts}_答案与解析.md"
    md_a.write_text("\n".join(lines), encoding="utf-8")
    docx_a = out_dir / f"练习题_{ts}_答案与解析.docx"
    md2docx(md_a, docx_a)

    # 答案 JSON（供批改用）
    (out_dir / f"练习题_{ts}_答案.json").write_text(
        json.dumps(answer_map, ensure_ascii=False, indent=2), encoding="utf-8")
    (ans_dir / f"练习题_{ts}_答案链接.json").write_text(
        json.dumps({"answer_file": str(out_dir / f"练习题_{ts}_答案.json"),
                    "timestamp": ts}, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"practice_md": md_p, "practice_docx": docx_p,
            "answer_md": md_a, "answer_docx": docx_a}


# ==================== 分阶段入口 ====================

def latest_mistake_json(date_str: str):
    """该日期下最新一份 错题数据_*.json"""
    d = MISTAKE_DIR / date_str / "文档"
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    return files[-1] if files else None


def load_mistakes_json(path: Path) -> list:
    """读错题 JSON 并重新归一化（题号清洗 / LaTeX 定界符）"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    qs = data.get("questions") if isinstance(data, dict) else data
    return [normalize_question(
        q,
        text_fields=("question_text", "wrong_answer", "correct_answer",
                     "analysis", "takeaway", "diagram_caption"),
        list_fields=("steps",),
    ) for q in (qs or [])]


def practice_stage(date_str: str, count: int, from_json: str = "") -> int:
    """只跑「出题」这一段：读人工审核后的错题 JSON → 生成练习题

    返回进程退出码（0 = 成功）
    """
    banner("🎯 出题阶段：读已审核的错题数据 → 出针对性练习")
    print(f"  日期: {date_str}")

    jp = Path(from_json) if from_json else latest_mistake_json(date_str)
    if not jp or not Path(jp).exists():
        print(f"    ❌ {date_str} 还没有错题数据 JSON")
        print("       请先跑「③ 识别整理」生成错题集，人工审核后再出题")
        return 2

    mistakes = load_mistakes_json(Path(jp))
    if not mistakes:
        print(f"    ❌ {jp.name} 里没有题目")
        return 2
    print(f"    来源: {Path(jp).name} ｜ {len(mistakes)} 道错题")

    sys.path.insert(0, str(BASE / "scripts"))
    from llm_provider import make_client, get_model
    try:
        client = make_client()
        text_model = get_model(vision=False)
    except Exception as e:
        print(f"\n  ❌ AI 初始化失败: {e}")
        return 3

    questions = generate_practice(mistakes, count, client, text_model)
    if not questions:
        print("    ❌ 出题失败（模型没返回可用 JSON），可重试或减小题数")
        return 4

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    out_practice = PRACTICE_DIR / date_str
    p = write_practice_docs(questions, out_practice, ts)
    print(f"    练习题    : {p['practice_docx'].name if p['practice_docx'].exists() else p['practice_md'].name}")
    print(f"    答案与解析: {p['answer_docx'].name if p['answer_docx'].exists() else p['answer_md'].name}")
    print()
    for i, q in enumerate(questions, 1):
        print(f"      [{i}] {q.get('target','')} → 答案 {q.get('answer','')}")
    print()
    print("  下一步: 打印练习题 → 手工批改 → 在看板点「录入批改」记录结果")
    return 0


def main():
    ap = argparse.ArgumentParser(description="错题流水线：识别错题 → 整理（出题可选）")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--count", type=int, default=5, help="练习题数量（只在 --stage practice/all 用到）")
    ap.add_argument("--max-images", type=int, default=0, help="只识别前 N 张图（试水用，配 --dry-run）")
    ap.add_argument("--from-json", default="",
                    help="不重新识图，直接用已有 错题数据_*.json 重新生成文档")
    ap.add_argument("--dry-run", action="store_true", help="只识别，不生成文档")
    ap.add_argument("--force", action="store_true", help="该日期图片全部重新识别（按来源图替换旧题）")
    ap.add_argument("--stage", choices=["all", "identify", "practice"], default="identify",
                    help="identify=识别并生成错题集（默认）；practice=只出题（可选）；all=识别+出题")
    args = ap.parse_args()

    if args.stage == "practice":
        return practice_stage(args.date, args.count, args.from_json)

    banner("🔁 错题识别：02_错题文件/<日期>/截图/ → 错题集"
           + (" →（可选）出题" if args.stage == "all" else ""))
    print(f"  日期: {args.date}")
    print(f"  图源: 02_错题文件/{args.date}/截图/（错题截图 / 红框整页 自动判断）")
    total_steps = 3

    sys.path.insert(0, str(BASE / "scripts"))
    import quick_mistakes as QM

    # 误放在项目根目录的图（不在 截图/ 里，扫不到）→ 提醒
    try:
        _strays = [f for f in (MISTAKE_DIR / args.date).iterdir()
                   if f.is_file() and f.suffix.lower() in IMAGE_EXTS]
    except OSError:
        _strays = []
    if _strays:
        print(f"    ⚠️ 有 {len(_strays)} 张图片放在 02_错题文件/{args.date}/ 根目录，"
              f"不在 截图/ 里，本次不会识别")
        print(f"       看板「① 收图」页可一键移入 截图/ 并识别")

    from llm_provider import make_client, get_model, describe

    mistakes, m = [], None

    # ---------------- 从已有 JSON 重建文档 ----------------
    if args.from_json:
        jp = Path(args.from_json)
        if not jp.exists():
            print(f"    ❌ 找不到 {jp}")
            return 2
        mistakes = load_mistakes_json(jp)
        print(f"    来源: {jp.name} ｜ {len(mistakes)} 道错题（跳过 AI 识图）")
        step(2, total_steps, "生成错题文档")
        mistakes = apply_corrections(mistakes, args.date)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        m = write_mistake_docs(mistakes, MISTAKE_DIR / args.date / "文档", ts)
        print(f"    错题集  : {m['set_docx'].name if m['set_docx'].exists() else m['set_md'].name}")
        print(f"    错题数据: {m['data_docx'].name if m['data_docx'].exists() else m['data_md'].name}")
        print(f"    JSON    : {m['json'].name}")
        if args.stage != "all":
            return 0

    else:
        # 预览（只识别，不写任何文件）
        if args.dry_run:
            images, label = find_images(args.date, args.max_images)
            if not images:
                print(f"    （{args.date} 没有待识别的图片：图片放 02_错题文件/{args.date}/截图/）")
                return 0
            print(f"    待识别: {len(images)} 张（{label}）")
            print(f"  模型: {describe()}")
            try:
                client = make_client()
                vision_model = get_model(vision=True)
            except Exception as e:
                print(f"\n  ❌ AI 初始化失败: {e}")
                return 3
            step(2, total_steps, "AI 识别错题（预览，不写文件）")
            mistakes = analyze_images(images, label, client, vision_model)
            print(f"\n    ✅ 识别到 {len(mistakes)} 道错题：")
            for i, q in enumerate(mistakes, 1):
                txt = (q.get("question_text") or "").replace("\n", " ")[:60]
                print(f"      [{i}] 题{q.get('question_number','?')} | {txt}…  →  {q.get('correct_answer','')}")
            print("\n  [预览模式] 不生成文档")
            return 0

        # ---- 正常识别：统一入口（= 看板按钮 / 后台 worker 用的同一套逻辑）----
        step(1, total_steps, "识别错题（红框图 / 截图 自动判断）")
        print(f"  模型: {describe()}")
        res = QM.process_pending([args.date], retry_failed=True, force=args.force)
        r = (res or {}).get(args.date) or {}
        if r.get("error"):
            print(f"    ❌ {r['error']}")
            return 1
        if not r:
            print(f"    （{args.date} 没有待识别的图片）")
            print(f"     图片放 02_错题文件/{args.date}/截图/ 会自动识别；全部重跑加 --force")
            mistakes = QM.load_latest_questions(args.date)
            if not mistakes:
                return 0
            print(f"    沿用已有错题 {len(mistakes)} 道（最新 错题数据_*.json）")
        else:
            print(f"    ✅ 识别 {r.get('images', 0)} 张图 → 新增 {r.get('added', 0)} 道，"
                  f"累计 {r.get('total', 0)} 道")
            if r.get("failed"):
                print(f"    ⚠️ {r['failed']} 张识别失败（可在看板「② 识别」页重试）")
            if r.get("doc"):
                print(f"    错题集: {Path(r['doc']).name}")
            mistakes = r.get("questions") or QM.load_latest_questions(args.date)

        step(2, total_steps, "整理错题文档")
        print(f"    输出目录: {MISTAKE_DIR / args.date / '文档'}")

        if args.stage != "all":
            print()
            print("=" * 60)
            print(f"  ✅ 错题集已生成（共 {len(mistakes)} 道）")
            print("=" * 60)
            print("  下一步（人工把关）:")
            print("    1. 打开 错题集_*.docx，核对题干 / 答案")
            print("    2. 有错就改 错题数据_*.json（或写 更正.json），再点「按 JSON 重建」")
            print("    3. 确认无误 → 看板「③ 审核」点「标记已审核」")
            print("=" * 60)
            return 0

    # ---------------- （可选）出练习题 ----------------
    if args.stage == "all":
        if not mistakes:
            print("    ⚠️ 没有错题，跳过出题")
            return 0
        print(f"  模型: {describe()}")
        try:
            client = make_client()
            text_model = get_model(vision=False)
        except Exception as e:
            print(f"\n  ❌ AI 初始化失败: {e}")
            return 3
        step(3, total_steps, "基于错题出针对性练习题（可选）")
        questions = generate_practice(mistakes, args.count, client, text_model)
        if not questions:
            print("    ⚠️ 出题失败，跳过")
            return 0
        out_practice = PRACTICE_DIR / args.date
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        p = write_practice_docs(questions, out_practice, ts)
        print(f"    练习题    : {p['practice_docx'].name if p['practice_docx'].exists() else p['practice_md'].name}")
        print(f"    答案与解析: {p['answer_docx'].name if p['answer_docx'].exists() else p['answer_md'].name}")
        for i, q in enumerate(questions, 1):
            print(f"      [{i}] {q.get('target','')} → 答案 {q.get('answer','')}")
    return 0


if __name__ == "__main__":
    main()
