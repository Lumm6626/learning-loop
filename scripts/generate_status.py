#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成 LEARNING_STATUS.md — 学习状态看板
从 learning_data 读取数据，输出一份人类可读的状态文件
这是 Loop Engineering 的"外循环记忆"要素
"""
import sys, os, json
from datetime import datetime, timedelta
from pathlib import Path

def load_json(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def mastery_bar(rate):
    filled = int(rate * 20)
    return "█" * filled + "░" * (20 - filled)

def status_emoji(mastery):
    if mastery < 0.3: return "🔴"
    elif mastery < 0.6: return "🟡"
    elif mastery < 0.8: return "🟢"
    return "✅"

def safe_print(text):
    try:
        print(text)
    except UnicodeEncodeError:
        # GBK 终端不支持 emoji，转成纯文本
        safe = text.encode('gbk', errors='replace').decode('gbk')
        print(safe)


def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("learning_data")
    
    kps = load_json(data_dir / "knowledge_points.json")
    mistakes = load_json(data_dir / "mistakes.json")
    sessions = load_json(data_dir / "sessions.json")
    
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    
    lines = []
    lines.append("# 📊 学习状态看板")
    lines.append("")
    lines.append(f"**生成时间**: {now.strftime('%Y-%m-%d %H:%M')}")
    lines.append("")
    
    # ========== 统计概览 ==========
    total_kps = len(kps)
    avg_mastery = sum(k.get("mastery", 0) for k in kps) / max(total_kps, 1)
    total_practiced = sum(s.get("score", 0) * len(s.get("results", {})) for s in sessions)
    total_sessions = len(sessions)
    
    # 计算本周练习次数
    week_ago = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    week_sessions = sum(1 for s in sessions if s.get("created_at", "")[:10] >= week_ago)
    
    lines.append("## 📈 概览")
    lines.append("")
    lines.append(f"| 指标 | 数值 |")
    lines.append(f"|------|------|")
    lines.append(f"| 知识点数 | {total_kps} |")
    lines.append(f"| 平均掌握度 | {avg_mastery:.1%} |")
    lines.append(f"| 错题总数 | {len(mistakes)} |")
    lines.append(f"| 练习次数 | {total_sessions} 次 |")
    lines.append(f"| 本周练习 | {week_sessions} 次 |")
    lines.append("")
    
    # ========== 按科目分组的掌握度 ==========
    by_subject = {}
    for kp in kps:
        subj = kp.get("subject", "未分类")
        by_subject.setdefault(subj, []).append(kp)
    
    lines.append("## 📚 科目掌握度")
    lines.append("")
    for subj, subj_kps in sorted(by_subject.items()):
        subj_avg = sum(k.get("mastery", 0) for k in subj_kps) / max(len(subj_kps), 1)
        bar = mastery_bar(subj_avg)
        lines.append(f"- **{subj}**: {bar} {subj_avg:.0%} ({len(subj_kps)} 知识点)")
    
    lines.append("")
    lines.append("---")
    lines.append("")
    
    # ========== 到期复习 ==========
    due_kps = []
    for kp in kps:
        next_review = kp.get("next_review", "")
        if next_review and next_review <= today:
            due_kps.append(kp)
    
    due_kps.sort(key=lambda k: k.get("mastery", 0))
    
    lines.append("## ⏰ 今日到期复习")
    lines.append("")
    if due_kps:
        lines.append(f"| 状态 | 知识点 | 科目 | 掌握度 | 逾期 | 连续练 |")
        lines.append(f"|------|--------|------|--------|------|--------|")
        for kp in due_kps:
            emoji = status_emoji(kp.get("mastery", 0))
            name = kp.get("name", "未知")
            subj = kp.get("subject", "?")
            mastery = kp.get("mastery", 0)
            last = kp.get("last_reviewed", "")
            overdue = ""
            if last:
                try:
                    last_dt = datetime.strptime(last, "%Y-%m-%d")
                    days = (now - last_dt).days
                    overdue = f"过期{days}天"
                except:
                    pass
            practiced = kp.get("total_practiced", 0)
            lines.append(f"| {emoji} | {name} | {subj} | {mastery:.0%} | {overdue} | {practiced}次 |")
    else:
        lines.append("🎉 今天没有到期复习的知识点！")
    
    lines.append("")
    lines.append("---")
    lines.append("")
    
    # ========== 薄弱知识点 TOP 5 ==========
    def weakness_score(kp):
        score = 1 - kp.get("mastery", 0)
        if kp.get("total_practiced", 0) == 0:
            score += 0.5
        next_rev = kp.get("next_review", "")
        if next_rev:
            try:
                days_over = (now - datetime.strptime(next_rev, "%Y-%m-%d")).days
                if days_over > 0:
                    score += min(0.5, days_over * 0.05)
            except:
                pass
        return score
    
    weak = sorted(kps, key=weakness_score, reverse=True)[:5]
    
    lines.append("## 🎯 薄弱知识点 TOP 5")
    lines.append("")
    lines.append("| # | 知识点 | 科目 | 掌握度 | 建议 |")
    lines.append("|---|--------|------|--------|------|")
    for i, kp in enumerate(weak, 1):
        name = kp.get("name", "未知")
        subj = kp.get("subject", "?")
        mastery = kp.get("mastery", 0)
        bar = mastery_bar(mastery)
        practiced = kp.get("total_practiced", 0)
        if practiced == 0:
            suggestion = "首次学习，先理解概念"
        elif mastery < 0.3:
            suggestion = "重点突破，每日练习"
        elif mastery < 0.6:
            suggestion = "持续巩固，隔天复习"
        else:
            suggestion = "定期维护"
        lines.append(f"| {i} | {name} | {subj} | {bar} {mastery:.0%} | {suggestion} |")
    
    lines.append("")
    lines.append("---")
    lines.append("")
    
    # ========== 最近练习记录 ==========
    recent = sorted(sessions, key=lambda s: s.get("created_at", ""), reverse=True)[:5]
    
    lines.append("## 📝 最近练习")
    lines.append("")
    if recent:
        lines.append("| 日期 | 分数 | 题目数 |")
        lines.append("|------|------|--------|")
        for s in recent:
            date = s.get("created_at", "?")[:10]
            score = s.get("score", 0)
            count = len(s.get("results", {}))
            lines.append(f"| {date} | {score:.0%} | {count} 题 |")
    else:
        lines.append("还没有练习记录，快去开始第一次练习吧！")
    
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 💡 今日建议")
    lines.append("")
    
    if due_kps:
        lines.append(f"👉 **先复习到期的 {len(due_kps)} 个知识点**，再练新的")
        lines.append(f"👉 运行: `python -m scripts.learnsys.main --data-dir learning_data --practice --count 5`")
    elif weak:
        lines.append(f"👉 **没有到期项，建议主动练习薄弱点**")
        lines.append(f"👉 优先: {weak[0].get('name', '?')} ({weak[0].get('subject', '?')})")
    else:
        lines.append("👉 系统暂无数据，先导入错题吧！")
    
    lines.append("")
    lines.append("---")
    lines.append(f"*由 generate_status.py 自动生成 · {now.strftime('%Y-%m-%d %H:%M')}*")
    
    output = "\n".join(lines)
    
    # 写入文件
    status_path = data_dir.parent / "STATUS.md"
    with open(status_path, "w", encoding="utf-8") as f:
        f.write(output)
    
    safe_print(f"[OK] STATUS.md 已生成 → {status_path}")
    # console 只打印概要，不打印全文（避免 emoji 报错）
    safe_print("[INFO] 打开 STATUS.md 查看完整看板")

if __name__ == "__main__":
    main()
