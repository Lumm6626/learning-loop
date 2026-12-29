#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成最终版错题文档：错题集（重做练习）+ 错题数据（完整版），数学格式"""
import os, json, subprocess, shutil, glob
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # = learning-loop/
TODAY = datetime.now().strftime('%Y-%m-%d')
OUTPUT_DIR = os.path.join(BASE, "02_错题文件", TODAY, "文档")
os.makedirs(OUTPUT_DIR, exist_ok=True)
NOW = datetime.now()
TS = NOW.strftime("%Y%m%d_%H%M")

questions = [
    {
        "id": 1, "qnum": "6",
        "latex": r"解方程：$\dfrac{1}{2}\left\{\dfrac{1}{2}\left[\dfrac{1}{2}\left(\dfrac{1}{2}y-3\right)-3\right]-3\right\}=1$",
        "wrong": "（不会做，题目下方空白）",
        "correct": r"$y=40$",
        "steps": [
            r"从最内层括号展开：$\dfrac{1}{2}\left(\dfrac{1}{2}y-3\right)=\dfrac{1}{4}y-\dfrac{3}{2}$",
            r"$\dfrac{1}{2}\left[\left(\dfrac{1}{4}y-\dfrac{3}{2}\right)-3\right]=\dfrac{1}{2}\left(\dfrac{1}{4}y-\dfrac{9}{2}\right)=\dfrac{1}{8}y-\dfrac{9}{4}$",
            r"$\dfrac{1}{2}\left\{\left(\dfrac{1}{8}y-\dfrac{9}{4}\right)-3\right\}=\dfrac{1}{2}\left(\dfrac{1}{8}y-\dfrac{21}{4}\right)=\dfrac{1}{16}y-\dfrac{21}{8}$",
            r"原式化为 $\dfrac{1}{16}y-\dfrac{21}{8}=1$，移项得 $\dfrac{1}{16}y=\dfrac{29}{8}$",
            r"两边乘16得 $y=\dfrac{29}{8}\times16=40$",
        ],
        "analysis": "多层嵌套括号的逐层展开不熟练。应从最内层括号开始，逐层向外，每去掉一层括号后先化简合并，再继续下一层。",
        "takeaway": r"**核心方法：从内到外，逐层展开。** 注意乘法分配律 $a(b+c)=ab+ac$，去括号时注意符号变化。",
    },
    {
        "id": 2, "qnum": "7(1)",
        "latex": r"解方程：$\dfrac{1}{3}(x+1)+\dfrac{1}{4}(2+x)+\dfrac{1}{5}(x+3)=4-\dfrac{1}{6}(x+4)$",
        "wrong": "（不会做，题目下方空白）",
        "correct": r"$x=2$",
        "steps": [
            r"各分母 $3,4,5,6$ 的最小公倍数为 $60$",
            r"两边同乘 $60$：$20(x+1)+15(2+x)+12(x+3)=240-10(x+4)$",
            r"去括号：$20x+20+30+15x+12x+36=240-10x-40$",
            r"合并：$47x+86=200-10x$",
            r"移项：$47x+10x=200-86$ → $57x=114$",
            r"系数化1：$x=2$",
        ],
        "analysis": "含分数系数的方程，去分母时各项同乘公倍数容易出错。特别注意常数项也要乘公分母，减号后面的项去分母后要加括号。",
        "takeaway": r"**去分母三注意：** ① 找各分母的最小公倍数；② 每一项都要乘（常数项不能漏）；③ 减号后面的项去分母后加括号。",
    },
    {
        "id": 3, "qnum": "7(2)",
        "latex": r"解方程：$\dfrac{x-2010}{97}+\dfrac{x-1}{2009}+\dfrac{3-x}{2007}=0$",
        "wrong": "（不会做，题目下方空白）",
        "correct": r"$x=2010$",
        "steps": [
            r"先观察规律——不要急着去分母。后两项合并：",
            r"$\dfrac{x-1}{2009}+\dfrac{3-x}{2007}=\dfrac{2007(x-1)+2009(3-x)}{2009\times2007}$",
            r"$=\dfrac{2007x-2007+6027-2009x}{2009\times2007}=\dfrac{-2x+4020}{2009\times2007}$",
            r"$=\dfrac{2(2010-x)}{2009\times2007}$",
            r"原式化为 $(x-2010)\left[\dfrac{1}{97}-\dfrac{2}{2009\times2007}\right]=0$",
            r"中括号内 $\neq0$，故 $x-2010=0$，得 $x=2010$",
            r"验算：第一项 $=0$，第二项 $=1$，第三项 $=-1$，和 $=0$ ✓",
        ],
        "analysis": "大数字系数的方程，直接去分母计算量过大。应先观察分子之间的数量关系，尝试合并部分项提取公因子。",
        "takeaway": r"**巧解思路：** 先观察分子数字规律，尝试合并部分项提取公因子，不要一上来就暴力去分母。",
    },
]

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

def md2docx(md_path, docx_path, label):
    r = subprocess.run([PANDOC, md_path, "-o", docx_path,
        "--from", "markdown+tex_math_dollars",
        "--to", "docx", "--mathml"], capture_output=True, text=True)
    if r.returncode == 0:
        print(f"  [DOCX] {label}")
    else:
        print(f"  [ERR] {label}: {r.stderr[:100]}")

# ---- 错题集（重做练习）----
md = [f"# 错题集（重做练习）", f"打印时间: {NOW.strftime('%Y-%m-%d %H:%M')}", ""]
for q in questions:
    md.append(f"{q['id']}、{q['latex']}")
    md.append("")
    md.append("")
md_path = os.path.join(OUTPUT_DIR, f"错题集_{TS}.md")
with open(md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(md))
print(f"[MD] 错题集 → {md_path}")

docx_path = os.path.join(OUTPUT_DIR, f"错题集_{TS}.docx")
md2docx(md_path, docx_path, "错题集")

# ---- 错题数据（完整版）----
md2 = [f"# 错题数据（完整版）", "", f"打印时间: {NOW.strftime('%Y-%m-%d %H:%M')}", "", "---", ""]
for q in questions:
    md2.append(f"## 第{q['id']}题（题号{q['qnum']}）")
    md2.append(""); md2.append("**【题目】**"); md2.append("")
    md2.append(q["latex"]); md2.append("")
    md2.append("**【错误答案】**"); md2.append("")
    md2.append(q["wrong"]); md2.append("")
    md2.append("**【正确答案】**"); md2.append("")
    md2.append(q["correct"]); md2.append("")
    md2.append("**【解题步骤】**"); md2.append("")
    for i, s in enumerate(q["steps"], 1):
        md2.append(f"{i}. {s}")
    md2.append(""); md2.append("**【错误分析】**"); md2.append("")
    md2.append(q["analysis"]); md2.append("")
    md2.append("**【重点思路】**"); md2.append("")
    md2.append(q["takeaway"]); md2.append("")
    md2.append("---"); md2.append("")

md_path2 = os.path.join(OUTPUT_DIR, f"错题数据_{TS}.md")
with open(md_path2, "w", encoding="utf-8") as f:
    f.write("\n".join(md2))
print(f"[MD] 错题数据 → {md_path2}")

docx_path2 = os.path.join(OUTPUT_DIR, f"错题数据_{TS}.docx")
md2docx(md_path2, docx_path2, "错题数据")

# ---- JSON（兼容 LearnSys 导入格式）----
data = [{
    "paper_name": "一元一次方程专项练习",
    "questions": [{
        "question_number": q["qnum"],
        "question_text": q["latex"],
        "wrong_answer": q["wrong"],
        "correct_answer": q["correct"],
        "analysis": q["analysis"],
        "subject": "数学",
    } for q in questions],
}]
json_path = os.path.join(OUTPUT_DIR, f"错题数据_{TS}.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print(f"[JSON] 错题数据 → {json_path}")

print(f"\n{'='*45}")
print(f"全部生成完成 → {OUTPUT_DIR}")
print(f"{'='*45}")
print(f"  错题集（重做练习）: 错题集_{TS}.md / .docx")
print(f"  错题数据（完整版）: 错题数据_{TS}.docx / .json")
