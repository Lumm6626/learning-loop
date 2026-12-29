#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
错题深度分析报告 — 从 learning_data 读取错题数据，
找出薄弱环节、错误模式和改进方向
"""
import sys, os, json
from datetime import datetime
from pathlib import Path
from collections import Counter

def load_json(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def safe_print(text):
    try:
        # Remove characters that GBK can't handle for console output
        cleaned = text.replace('░', '-').replace('█', '#').replace('[!]', '[!]').replace('✅', '[OK]')
        print(cleaned)
    except UnicodeEncodeError:
        safe = cleaned.encode('gbk', errors='replace').decode('gbk')
        print(safe)

def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("learning_data")

    mistakes = load_json(data_dir / "mistakes.json")
    kps = load_json(data_dir / "knowledge_points.json")
    sessions = load_json(data_dir / "sessions.json")

    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = []
    lines.append("=" * 55)
    lines.append("  错题深度分析报告")
    lines.append(f"  生成时间: {now}")
    lines.append(f"  总错题: {len(mistakes)}  |  知识点: {len(kps)}")
    lines.append("=" * 55)

    # ========== 1. 错题全景 ==========
    lines.append("")
    lines.append("一、全部错题一览")
    lines.append("-" * 55)

    for i, m in enumerate(mistakes, 1):
        lines.append(f"\n  [{i}] 题号: {m.get('source_file','')} / {m.get('question_number','')}")
        lines.append(f"      题目: {m.get('question_text','')[:60]}")
        wrong = m.get('wrong_answer', '')
        if wrong:
            lines.append(f"      错误答案: {wrong[:40]}")
        correct = m.get('correct_answer', '')
        if correct:
            lines.append(f"      正确答案: {correct[:50]}")
        analysis = m.get('analysis', '')
        if analysis:
            lines.append(f"      原因分析: {analysis[:60]}")

    # ========== 2. 错误模式分类 ==========
    lines.append("")
    lines.append("二、错误模式分类")
    lines.append("-" * 55)

    # 从每个错题的分析文本推断错误模式
    error_patterns = []
    error_detail = []

    for m in mistakes:
        text = (m.get('question_text','') + ' ' + m.get('analysis','')).lower()
        number = m.get('question_number', '?')

        if any(kw in text for kw in ['括号', '展开', '分配律', '去括号']):
            error_patterns.append("括号展开错误")
            error_detail.append((number, "括号展开错误", "去括号时符号变化或分配律应用出错"))
        if any(kw in text for kw in ['分母', '公倍数', '通分', '分数']):
            error_patterns.append("去分母/分数处理")
            error_detail.append((number, "去分母/分数处理", "含分数系数的方程，找最小公倍数或各项同乘时出错"))
        if any(kw in text for kw in ['大数', '数字大', '暴力', '笨', '巧解', '整体代换', '规律']):
            error_patterns.append("大数巧解策略")
            error_detail.append((number, "大数巧解策略", "面对大数字系数时缺少观察规律、整体代换的意识"))
        if any(kw in text for kw in ['概念', '等式', '代数式', '区分', '混淆', '定义']):
            error_patterns.append("基础概念混淆")
            error_detail.append((number, "基础概念混淆", "等式、代数式等基础概念的定义和判别不清晰"))
        if any(kw in text for kw in ['移项', '变号', '符号']):
            error_patterns.append("移项变号错误")
            error_detail.append((number, "移项变号错误", "移项时忘记变号或变号规则不熟"))
        if any(kw in text for kw in ['合并同类项']):
            error_patterns.append("合并同类项错误")
            error_detail.append((number, "合并同类项错误", "合并同类项时系数计算或符号处理出错"))

    pattern_counts = Counter(error_patterns)
    if pattern_counts:
        lines.append("")
        sep = '-' * 20
        lines.append(f"  {'错误类型':<20}  {'出现次数':>8}")
        lines.append(f"  {sep}  {'-'*8}")
        for pattern, cnt in pattern_counts.most_common():
            bar = "#" * cnt + "-" * (5 - cnt)
            lines.append(f"  {pattern:20s}  {bar}  {cnt}次")
    else:
        lines.append("  暂未分类（知识点提取较粗）")

    # ========== 3. 每个错题的详细分析 ==========
    lines.append("")
    lines.append("三、逐题诊断与改进建议")
    lines.append("-" * 55)

    for i, (num, ptype, desc) in enumerate(error_detail, 1):
        lines.append(f"\n  [{i}] 题号 {num}")
        lines.append(f"      分类: {ptype}")
        lines.append(f"      诊断: {desc}")
        # 给出针对性的改进建议
        if "括号" in ptype:
            lines.append(f"      建议: ① 从最内层括号开始逐层向外 ② 每步去括号后先化简再继续")
            lines.append(f"            ③ 练习: (2x-1)-3(4x+2)=5(3x+2)+1")
        elif "分母" in ptype:
            lines.append(f"      建议: ① 找各分母的最小公倍数 ② 每一项都要乘（含常数项）")
            lines.append(f"            ③ 练习: x/3 + (x-1)/4 = 2 - (x+2)/6")
        elif "巧解" in ptype:
            lines.append(f"      建议: ① 先观察分子/分母的数字规律 ② 尝试整体代换设 t = x - a")
            lines.append(f"            ③ 练习: (x-1)/2 + (x-2)/3 + (x-3)/4 = 4")
        elif "概念" in ptype:
            lines.append(f"      建议: ① 画概念对比表 ② 等式=含等号，代数式=不含等号/不等号")
            lines.append(f"            ③ 练习: 判断 3x+2, 5=2+3, x>1, (a+b)/2 各属于什么")
        elif "移项" in ptype:
            lines.append(f"      建议: ① 移项口诀：过等号，变符号 ② 把含未知数的项放左边")
        elif "同类" in ptype:
            lines.append(f"      建议: ① 先圈出同类项再合并 ② 系数相加时注意正负号")

    # ========== 4. 整体分析与下一步重点 ==========
    lines.append("")
    lines.append("四、总结与下一步重点")
    lines.append("-" * 55)

    top_patterns = [p for p, c in pattern_counts.most_common(2)] if pattern_counts else []
    lines.append("")
    if pattern_counts:
        lines.append(f"  最突出的薄弱点: {'、'.join(top_patterns)}")
    lines.append(f"")
    lines.append(f"  目前知识点数: {len(kps)}，平均掌握度有待提高")
    lines.append(f"  建议下一步练习方向:")
    lines.append(f"")

    if "括号展开错误" in top_patterns:
        lines.append(f"    [!] 重点1：多层括号展开")
        lines.append(f"         逐层去括号 → 每步化简 → 养成从内到外的习惯")
    if "去分母/分数处理" in top_patterns:
        lines.append(f"    [!] 重点2：分数系数方程")
        lines.append(f"         找公分母 → 各项同乘 → 注意常数项不要漏")
    if "基础概念混淆" in top_patterns:
        lines.append(f"    [!] 重点3：基础概念厘清")
        lines.append(f"         等式 vs 代数式 vs 不等式 → 抓核心特征")
    if "大数巧解策略" in top_patterns:
        lines.append(f"    [!] 重点4：观察与巧解")
        lines.append(f"         先看数字规律再动笔 → 整体代换 → 避免暴力计算")

    lines.append(f"")
    lines.append(f"  当前数据来源: 第31-38页 一元一次方程专项练习")
    lines.append(f"  建议补充更多不同题型的错题，覆盖更全面的知识点")
    lines.append("")
    lines.append("=" * 55)

    output = "\n".join(lines)

    # 写入文件
    output_path = data_dir.parent / "错题分析报告.md"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(output)

    safe_print(output)
    safe_print(f"\n[OK] 报告已保存 → {output_path}")

if __name__ == "__main__":
    main()
