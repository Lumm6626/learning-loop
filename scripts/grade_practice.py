#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
批改练习题 — 答题后运行，自动批改

适配新目录结构：03_练习题/YYYY-MM-DD/ 下存放练习题与答题记录。
"""
import sys, os, json, re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PRACTICE_ROOT = BASE / "03_练习题"

# 找最新答案文件（可能跨日期文件夹）
ans_candidates = sorted(
    [p for p in PRACTICE_ROOT.glob("*/练习题_*_答案.json") if "链接" not in p.name],
    key=lambda p: p.stat().st_mtime,
)
if not ans_candidates:
    print('[ERR] 没有找到答案文件（先跑「一键处理.bat」出题）')
    sys.exit(1)

ans_file = ans_candidates[-1]
date_dir = ans_file.parent
ANSWER_DIR = date_dir / "答题记录"
ANSWER_DIR.mkdir(parents=True, exist_ok=True)

ts = ans_file.name.replace('练习题_', '').replace('_答案.json', '')

with open(ans_file, 'r', encoding='utf-8') as f:
    answers = json.load(f)

# 读答题文件
submit_file = ANSWER_DIR / f'答题_{ts}.json'
if not submit_file.exists():
    print(f'请先创建答题文件:')
    print(f'  {submit_file}')
    print()
    print('格式:')
    print('  {"第1题": "x=78", "第2题": "x=1/37", "第3题": "x=2015"}')
    sys.exit(1)

with open(submit_file, 'r', encoding='utf-8') as f:
    user_answers = json.load(f)

# 批改
correct = 0
total = len(answers)
results = []

print(f'批改结果 ({ts})')
print('=' * 40)

for qid in sorted(answers.keys(), key=lambda x: int(re.search(r'\d+', x).group())):
    qdata = answers[qid]
    user_ans = user_answers.get(qid, '').strip()
    correct_ans = qdata['answer'].strip()
    target = qdata.get('target', '')

    # 宽松匹配
    ans_clean = re.sub(r'\s+', '', correct_ans.lower())
    user_clean = re.sub(r'\s+', '', user_ans.lower())

    if len(ans_clean) < 15:
        is_correct = ans_clean == user_clean
    else:
        key_parts = re.split(r'[，。；：、\n]', ans_clean)
        key_parts = [p.strip() for p in key_parts if len(p.strip()) > 4]
        if key_parts:
            matches = sum(1 for p in key_parts if p in user_clean)
            is_correct = matches >= len(key_parts) * 0.4
        else:
            is_correct = ans_clean in user_clean or user_clean in ans_clean

    results.append((qid, is_correct, user_ans, correct_ans, target))
    if is_correct:
        correct += 1

# 输出
for qid, is_correct, user_a, correct_a, target in results:
    mark = '✅' if is_correct else '❌'
    print(f'\n{qid} ({target}): {mark}')
    print(f'  你的答案: {user_a or "(空)"}')
    if not is_correct:
        print(f'  标准答案: {correct_a[:80]}')

print(f'\n{"="*40}')
score = correct / max(total, 1)
print(f'正确率: {correct}/{total} = {score:.0%}')

if score >= 0.8:
    print('\n🌟 恭喜！掌握度 80%+，可以进入下一阶段！')
elif score >= 0.5:
    print(f'\n📝 正确率过半，还有 {total-correct} 道需巩固，建议再做一轮')
else:
    print(f'\n📚 正确率偏低，建议先复习错题分析报告再重做')

# 保存批改记录
result_file = ANSWER_DIR / f'批改结果_{ts}.json'
with open(result_file, 'w', encoding='utf-8') as f:
    json.dump({
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'total': total,
        'correct': correct,
        'score': score,
        'details': [{'question': r[0], 'correct': r[1], 'target': r[4]} for r in results],
    }, f, ensure_ascii=False, indent=2)
print(f'\n批改记录 → {result_file}')
