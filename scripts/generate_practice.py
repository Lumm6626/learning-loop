#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成针对性练习题 — 两遍AI流程：
  Pass 1: 分析原错题的难点/目标/数学结构
  Pass 2: 基于分析结果出题（同等或略难）
  输出：Word（数学格式）+ Markdown + 答案 JSON
"""
import sys, os, json, subprocess, shutil, glob
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # = learning-loop/
TODAY = datetime.now().strftime('%Y-%m-%d')
MISTAKE_DIR = os.path.join(BASE, "02_错题文件", TODAY, "文档")
OUTPUT_DIR = os.path.join(BASE, "03_练习题", TODAY)
ANSWER_DIR = os.path.join(OUTPUT_DIR, "答题记录")
def _find_pandoc():
    if os.environ.get("PANDOC"):
        return os.environ["PANDOC"]
    w = shutil.which("pandoc")
    if w:
        return w
    la = os.environ.get("LOCALAPPDATA", "")
    g = glob.glob(os.path.join(la, "Microsoft/WinGet/Packages/JohnMacFarlane.Pandoc*/pandoc-*/pandoc.exe"))
    if g:
        return g[0]
    return r"C:/Program Files/Pandoc/pandoc.exe"

PANDOC = _find_pandoc()
TS = datetime.now().strftime('%Y%m%d_%H%M')

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(ANSWER_DIR, exist_ok=True)

# ===== 调用 AI 出题器 =====
sys.path.insert(0, BASE)
from scripts.ai_generator import generate

print("=" * 45)
print("  Pass 1: AI 分析错题结构")
print("  Pass 2: 基于分析生成新题")
print("=" * 45)
print()

questions = generate()

if not questions:
    print("[ERR] 出题失败")
    sys.exit(1)

# ===== 生成 Markdown =====
md_lines = [
    f"# 针对性练习题",
    f"打印时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
    "",
    "---",
    "",
]

for q in questions:
    md_lines.append(f"{q['id']}、{q['content']}")
    md_lines.append("")
    md_lines.append("")

md_path = os.path.join(OUTPUT_DIR, f"练习题_{TS}.md")
with open(md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(md_lines))
print(f"\n[MD] 练习题 → {md_path}")

# ===== 转 Word =====
docx_path = os.path.join(OUTPUT_DIR, f"练习题_{TS}.docx")
r = subprocess.run(
    [PANDOC, md_path, "-o", docx_path,
     "--from", "markdown+tex_math_dollars",
     "--to", "docx", "--mathml"],
    capture_output=True, text=True
)
if r.returncode == 0:
    print(f"[DOCX] 练习题 → {docx_path}")
else:
    print(f"[ERR] pandoc: {r.stderr[:100]}")

# ===== 答案 JSON =====
answers = {}
for q in questions:
    key = f"第{q['id']}题"
    answers[key] = {
        "content": q.get("content", ""),
        "answer": q.get("answer", ""),
        "steps": q.get("steps", []),
        "target": q.get("target", ""),
    }

ans_path = os.path.join(OUTPUT_DIR, f"练习题_{TS}_答案.json")
with open(ans_path, "w", encoding="utf-8") as f:
    json.dump(answers, f, ensure_ascii=False, indent=2)
print(f"[JSON] 答案 → {ans_path}")

# ===== 答案链接（批改用）=====
link_path = os.path.join(ANSWER_DIR, f"练习题_{TS}_答案链接.json")
with open(link_path, "w", encoding="utf-8") as f:
    json.dump({"answer_file": ans_path, "timestamp": TS}, f, ensure_ascii=False, indent=2)

# ===== 生成答案与解析 Word =====
# 为每类题型写出解题步骤
solution_texts = {
    "多层括号展开": [
        "从最内层括号开始，逐层向外展开：",
        r"第1层：$\dfrac{1}{n}x - b$",
        r"第2层：$\dfrac{1}{n^2}x - \dfrac{b}{n} - b = \dfrac{1}{n^2}x - b(1+\dfrac{1}{n})$",
        r"第3层：$\dfrac{1}{n^3}x - \dfrac{b}{n^2} - \dfrac{b}{n} - b = \dfrac{1}{n^3}x - b(1+\dfrac{1}{n}+\dfrac{1}{n^2})$",
        r"第4层：$\dfrac{1}{n^4}x - b(\dfrac{1}{n^3}+\dfrac{1}{n^2}+\dfrac{1}{n}+1) = c$",
        "然后移项求解即可。",
    ],
    "分数系数去分母": [
        "去掉分母，方程两边同乘各分母的最小公倍数：",
        r"$\text{LCM}(3,4,5,6) = 60$",
        "每一项都要乘 60，注意常数项和减号后的项也要乘：",
        r"$60 \times \dfrac{1}{3}(x+p) + 60 \times \dfrac{1}{4}(q+x) + 60 \times \dfrac{1}{5}(x+r) = 60 \times s - 60 \times \dfrac{1}{6}(x+t)$",
        r"化简得：$20(x+p) + 15(q+x) + 12(x+r) = 60s - 10(x+t)$",
        "去括号 → 合并同类项 → 移项 → 系数化1，即可求出解。",
    ],
    "大数字巧解": [
        "观察分子分母的规律，不要直接去分母：",
        r"当 $x = n$ 时：",
        r"第一项 $\dfrac{n-n}{d_1} = 0$",
        r"第二项 $\dfrac{n-1}{n-1} = 1$",
        r"第三项 $\dfrac{(n-d_3)-n}{d_3} = \dfrac{-d_3}{d_3} = -1$",
        r"三项相加：$0 + 1 + (-1) = 0$，等式成立。",
        r"$\therefore x = n$ 是方程的解。",
        "验算即可确认。",
    ],
}

# 构建答案 Markdown（含解题步骤）
ans_md = [f"# 练习题答案与解析", f"打印时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}", "", "---", ""]

for q in questions:
    target = q.get("target", "?")
    content = q.get("content", "")
    answer = q.get("answer", "")

    ans_md.append(f"## 第{q['id']}题 [{target}]")
    ans_md.append("")
    ans_md.append("**【题目】**")
    ans_md.append("")
    ans_md.append(content)
    ans_md.append("")
    ans_md.append(f"**【答案】** {answer}")
    ans_md.append("")
    ans_md.append("**【解题步骤】**")
    ans_md.append("")

    # 从题型模板获取步骤
    steps = solution_texts.get(target, ["（解题方法见错题分析报告）"])
    for i, step in enumerate(steps, 1):
        ans_md.append(f"{i}. {step}")

    ans_md.append("")
    ans_md.append("---")
    ans_md.append("")

ans_md_path = os.path.join(OUTPUT_DIR, f"练习题_{TS}_答案与解析.md")
with open(ans_md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(ans_md))
print(f"[MD] 答案与解析 → {ans_md_path}")

# 转 Word
ans_docx_path = os.path.join(OUTPUT_DIR, f"练习题_{TS}_答案与解析.docx")
r = subprocess.run(
    [PANDOC, ans_md_path, "-o", ans_docx_path,
     "--from", "markdown+tex_math_dollars",
     "--to", "docx", "--mathml"],
    capture_output=True, text=True
)
if r.returncode == 0:
    print(f"[DOCX] 答案与解析 → {ans_docx_path}")
else:
    print(f"[ERR] pandoc: {r.stderr[:100]}")

# ===== 结果预览 =====
print(f"\n{'='*45}")
print(f"共 {len(questions)} 道题")
print(f"{'='*45}")
for q in questions:
    target = q.get("target", "?")
    content = q.get("content", "")
    answer = q.get("answer", "")
    steps = q.get("steps", [])
    print(f"\n第{q['id']}题 [{target}]")
    print(f"  题目: {content[:80]}...")
    print(f"  答案: {answer[:60]}...")
    print(f"  步骤: {len(steps)}步")
    if steps:
        print(f"  第1步: {steps[0][:50]}...")
