#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将错题数据转换为 Obsidian 笔记
每次导入新错题后运行，自动生成 .md 笔记到 笔记/错题笔记/
"""
import sys, os, json, re
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES_DIR = os.path.join(BASE, '笔记', '错题笔记')
KNOWLEDGE_DIR = os.path.join(BASE, '笔记', '知识笔记')

os.makedirs(NOTES_DIR, exist_ok=True)
os.makedirs(KNOWLEDGE_DIR, exist_ok=True)


def generate_obsidian_notes(mistakes_json_path):
    """从错题数据 JSON 生成 Obsidian 笔记"""
    if not os.path.exists(mistakes_json_path):
        print(f'[ERR] 文件不存在: {mistakes_json_path}')
        return

    with open(mistakes_json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 兼容两种 JSON 格式
    questions = data if isinstance(data, list) else data.get('questions', [])

    # 如果是 list of papers
    if isinstance(data, list):
        questions = []
        for paper in data:
            questions.extend(paper.get('questions', []))

    count = 0
    for q in questions:
        qnum = q.get('question_number', '?')
        text = q.get('question_text', '')
        wrong = q.get('wrong_answer', '')
        correct = q.get('correct_answer', '')
        analysis = q.get('analysis', '')
        subject = q.get('subject', '数学')
        source = q.get('source_file', '')

        # 清理 LaTeX 标签
        text_clean = re.sub(r'\$+', '', text).strip()

        # 推断知识点
        kp_guess = '一元一次方程'
        if '括号' in analysis or '展开' in analysis or '嵌套' in analysis:
            kp_guess = '多层括号展开'
        elif '分母' in analysis or '公倍' in analysis or '分数系数' in analysis:
            kp_guess = '分数系数去分母'
        elif '大数' in analysis or '巧解' in analysis or '观察' in analysis or '规律' in analysis:
            kp_guess = '大数字巧解'

        today = datetime.now().strftime('%Y-%m-%d')
        filename = f'{today}_第{qnum}题_{kp_guess}.md'
        filepath = os.path.join(NOTES_DIR, filename)

        note = f"""---
date: {today}
source: "{source}"
subject: {subject}
knowledge_point: "[[{kp_guess}]]"
difficulty: 4/5
status: 待复习
tags:
  - 错题
  - {subject}
---

# 错题：{kp_guess}

**原题：** ${text_clean}$

**错误答案：** {wrong or '（不会做）'}

**正确答案：** {correct or '待补充'}

**错误分析：** {analysis or '待补充'}

## 关联知识点
- [[{kp_guess}]]
- [[一元一次方程]]

## 复习记录
| 日期 | 掌握度 | 备注 |
|------|--------|------|
| {today} | 0% | 首次录入 |
"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(note)
        count += 1
        print(f'  [OK] {filename}')

    print(f'\n生成 {count} 篇 Obsidian 笔记 → {NOTES_DIR}')
    print('在 Obsidian 中打开图谱视图 (Graph View) 查看关联')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        # 默认找最新的错题数据
        doc_dir = os.path.join(BASE, '02_错题文件')
        import glob
        for d in sorted(os.listdir(doc_dir), reverse=True):
            pattern = os.path.join(doc_dir, d, '文档', '错题数据_*.json')
            files = sorted(glob.glob(pattern))
            if files:
                generate_obsidian_notes(files[-1])
                sys.exit(0)
        print('[ERR] 没有找到错题数据文件')
    else:
        generate_obsidian_notes(sys.argv[1])
