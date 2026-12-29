#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成可视化进度看板 (HTML) — 每次运行刷新最新进度
打开 progress.html 即可在浏览器中查看
"""
import json, os, sys, base64
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA_DIR = BASE / "learning_data"
OUTPUT = str(BASE / "progress.html")

def load(name):
    p = DATA_DIR / name
    if p.exists():
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

kps = load("knowledge_points.json")
mistakes = load("mistakes.json")
sessions = load("sessions.json")

# ===== 计算统计数据 =====
total_kps = len(kps)
avg_mastery = sum(k.get("mastery", 0) for k in kps) / max(total_kps, 1)

# 按科目分组
by_subject = {}
for kp in kps:
    s = kp.get("subject", "未分类")
    by_subject.setdefault(s, []).append(kp)

# 各知识点掌握度数据
kp_rows = []
for kp in sorted(kps, key=lambda x: x.get("mastery", 0)):
    m = kp.get("mastery", 0)
    pct = int(m * 100)
    due = kp.get("next_review", "")
    today = datetime.now().strftime("%Y-%m-%d")
    status = "🟢" if (due and due > today) else ("🔴" if due and due <= today else "⚪")
    kp_rows.append((kp.get("name", "?"), kp.get("subject", "?"), pct, status, kp.get("total_practiced", 0)))

# 练习历史（最近10次）
recent_sessions = sorted(sessions, key=lambda s: s.get("created_at", ""), reverse=True)[:10]
session_rows = []
for s in recent_sessions:
    date = s.get("created_at", "?")[:10]
    score = s.get("score", 0)
    count = len(s.get("results", {}))
    session_rows.append((date, int(score*100), count))

# 薄弱项
weak = sorted(kps, key=lambda k: (
    1 - k.get("mastery", 0) + (0.3 if k.get("total_practiced", 0) == 0 else 0)
), reverse=True)[:5]

# 错题统计
mistake_count = len(mistakes)

# 本周练习
week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
week_sessions = sum(1 for s in sessions if s.get("created_at", "")[:10] >= week_ago)

# 到期复习数
today = datetime.now().strftime("%Y-%m-%d")
due_count = sum(1 for k in kps if k.get("next_review", "") and k["next_review"] <= today)

# ===== 渲染 HTML =====
html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>📊 学习进度看板</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, 'Microsoft YaHei', sans-serif; background: #f0f2f5; color: #333; padding: 20px; }}
  .container {{ max-width: 1000px; margin: 0 auto; }}

  /* 头部 */
  .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; border-radius: 16px; padding: 30px; margin-bottom: 20px; }}
  .header h1 {{ font-size: 28px; margin-bottom: 8px; }}
  .header .sub {{ font-size: 14px; opacity: 0.85; }}

  /* 概览卡片 */
  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 20px; }}
  .stat-card {{ background: white; border-radius: 12px; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
  .stat-card .num {{ font-size: 32px; font-weight: 700; }}
  .stat-card .label {{ font-size: 13px; color: #888; margin-top: 4px; }}

  /* 卡片通用 */
  .card {{ background: white; border-radius: 12px; padding: 24px; margin-bottom: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
  .card h2 {{ font-size: 18px; margin-bottom: 16px; padding-bottom: 10px; border-bottom: 2px solid #f0f2f5; }}
  .card h2 .badge {{ font-size: 13px; background: #667eea; color: white; padding: 2px 10px; border-radius: 20px; margin-left: 8px; }}

  /* 进度条 */
  .bar-row {{ display: flex; align-items: center; margin-bottom: 10px; }}
  .bar-label {{ width: 160px; font-size: 14px; flex-shrink: 0; }}
  .bar-label .subj {{ font-size: 11px; color: #999; }}
  .bar-track {{ flex: 1; height: 20px; background: #f0f2f5; border-radius: 10px; overflow: hidden; position: relative; }}
  .bar-fill {{ height: 100%; border-radius: 10px; transition: width 0.5s; }}
  .bar-pct {{ width: 45px; text-align: right; font-size: 13px; font-weight: 600; flex-shrink: 0; }}
  .bar-status {{ width: 24px; text-align: center; flex-shrink: 0; }}

  /* 练习历史 */
  .session-row {{ display: flex; align-items: center; padding: 8px 0; border-bottom: 1px solid #f5f5f5; }}
  .session-row:last-child {{ border: none; }}
  .session-date {{ width: 100px; font-size: 13px; color: #888; }}
  .session-bar {{ flex: 1; height: 14px; background: #f0f2f5; border-radius: 7px; overflow: hidden; }}
  .session-fill {{ height: 100%; border-radius: 7px; }}
  .session-score {{ width: 50px; text-align: right; font-size: 13px; font-weight: 600; }}

  /* 薄弱列表 */
  .weak-item {{ display: flex; align-items: center; padding: 10px 0; border-bottom: 1px solid #f5f5f5; }}
  .weak-rank {{ width: 28px; height: 28px; border-radius: 50%; background: #fee2e2; color: #dc2626; text-align: center; line-height: 28px; font-weight: 700; font-size: 13px; margin-right: 12px; flex-shrink: 0; }}
  .weak-info {{ flex: 1; }}
  .weak-name {{ font-size: 14px; font-weight: 600; }}
  .weak-subj {{ font-size: 12px; color: #999; }}
  .weak-bar {{ width: 120px; height: 10px; background: #f0f2f5; border-radius: 5px; overflow: hidden; flex-shrink: 0; }}
  .weak-fill {{ height: 100%; border-radius: 5px; }}

  /* 轮次卡片 */
  .round {{ display: flex; align-items: center; padding: 14px; margin-bottom: 10px; border-radius: 10px; border-left: 4px solid; }}
  .round.done {{ background: #f0fdf4; border-color: #22c55e; }}
  .round.current {{ background: #eff6ff; border-color: #3b82f6; }}
  .round.pending {{ background: #fafafa; border-color: #d4d4d4; }}
  .round-num {{ width: 36px; height: 36px; border-radius: 50%; text-align: center; line-height: 36px; font-weight: 700; font-size: 16px; margin-right: 14px; flex-shrink: 0; }}
  .round.done .round-num {{ background: #22c55e; color: white; }}
  .round.current .round-num {{ background: #3b82f6; color: white; }}
  .round.pending .round-num {{ background: #d4d4d4; color: white; }}
  .round-info {{ flex: 1; }}
  .round-title {{ font-size: 14px; font-weight: 600; }}
  .round-desc {{ font-size: 12px; color: #888; }}
  .round-status {{ font-size: 13px; font-weight: 600; }}
  .round.done .round-status {{ color: #22c55e; }}
  .round.current .round-status {{ color: #3b82f6; }}

  /* 颜色工具 */
  .green {{ background: #22c55e; }}
  .yellow {{ background: #eab308; }}
  .red {{ background: #ef4444; }}
  .blue {{ background: #3b82f6; }}
</style>
</head>
<body>
<div class="container">

  <!-- 头部 -->
  <div class="header">
    <h1>📊 学习进度看板</h1>
    <div class="sub">最后更新: {datetime.now().strftime('%Y-%m-%d %H:%M')} ｜ 第1轮复习</div>
  </div>

  <!-- 概览卡片 -->
  <div class="stats">
    <div class="stat-card"><div class="num">{total_kps}</div><div class="label">📚 知识点</div></div>
    <div class="stat-card"><div class="num">{avg_mastery:.0%}</div><div class="label">🎯 平均掌握度</div></div>
    <div class="stat-card"><div class="num">{mistake_count}</div><div class="label">📝 错题数</div></div>
    <div class="stat-card"><div class="num">{len(sessions)}</div><div class="label">✍️ 练习次数</div></div>
    <div class="stat-card"><div class="num">{week_sessions}</div><div class="label">📅 本周练习</div></div>
    <div class="stat-card"><div class="num" style="color:{'#ef4444' if due_count>0 else '#22c55e'}">{due_count}</div><div class="label">⏰ 到期复习</div></div>
  </div>

  <!-- 复习轮次进度 -->
  <div class="card">
    <h2>🔄 复习轮次进度</h2>
    <div class="round done">
      <div class="round-num">1</div>
      <div class="round-info"><div class="round-title">错题整理</div><div class="round-desc">OCR识别 → 数据整理 → 生成文档</div></div>
      <div class="round-status">✅ 已完成</div>
    </div>
    <div class="round done">
      <div class="round-num">2</div>
      <div class="round-info"><div class="round-title">知识点导入</div><div class="round-desc">导入知识图谱 → 分析报告</div></div>
      <div class="round-status">✅ 已完成</div>
    </div>
    <div class="round current">
      <div class="round-num">3</div>
      <div class="round-info"><div class="round-title">针对性训练</div><div class="round-desc">AI出题 → 答题 → 批改</div></div>
      <div class="round-status">⏳ 进行中</div>
    </div>
    <div class="round pending">
      <div class="round-num">4</div>
      <div class="round-info"><div class="round-title">掌握度评估</div><div class="round-desc">判断是否掌握 → 进入下一轮或继续巩固</div></div>
      <div class="round-status">⏸ 待开始</div>
    </div>
  </div>

  <!-- 各知识点掌握度 -->
  <div class="card">
    <h2>📈 各知识点掌握度</h2>
    { ''.join(
        f'''<div class="bar-row">
          <div class="bar-status">{s}</div>
          <div class="bar-label">{n}<div class="subj">{subj}</div></div>
          <div class="bar-track"><div class="bar-fill {'green' if p>=80 else 'yellow' if p>=50 else 'red'}" style="width:{p}%"></div></div>
          <div class="bar-pct">{p}%</div>
        </div>'''
        for n, subj, p, s, _ in kp_rows
    ) if kp_rows else '<p style="color:#999">暂无知识点数据</p>'
    }
  </div>

  <!-- 薄弱知识点 TOP 5 -->
  <div class="card">
    <h2>🎯 薄弱知识点 TOP {min(len(weak),5)}</h2>
    { ''.join(
        f'''<div class="weak-item">
          <div class="weak-rank">{i+1}</div>
          <div class="weak-info">
            <div class="weak-name">{k.get('name','?')}</div>
            <div class="weak-subj">{k.get('subject','?')} ｜ 练习{k.get('total_practiced',0)}次</div>
          </div>
          <div class="weak-bar">
            <div class="weak-fill {'green' if k.get('mastery',0)>=0.8 else 'yellow' if k.get('mastery',0)>=0.5 else 'red'}" style="width:{k.get('mastery',0)*100:.0f}%"></div>
          </div>
        </div>'''
        for i, k in enumerate(weak)
    ) if weak else '<p style="color:#999">暂无薄弱点数据</p>'
    }
  </div>

  <!-- 练习历史 -->
  <div class="card">
    <h2>📝 练习历史 <span class="badge">最近 {len(session_rows)} 次</span></h2>
    { ''.join(
        f'''<div class="session-row">
          <div class="session-date">{d}</div>
          <div class="session-bar">
            <div class="session-fill {'green' if s>=80 else 'yellow' if s>=50 else 'red'}" style="width:{s}%"></div>
          </div>
          <div class="session-score">{s}%</div>
        </div>'''
        for d, s, c in session_rows
    ) if session_rows else '<p style="color:#999">还没有练习记录</p>'
    }
  </div>

  <!-- 底部 -->
  <div style="text-align:center;font-size:12px;color:#aaa;padding:20px">
    由 generate_progress.py 自动生成 · {datetime.now().strftime('%Y-%m-%d %H:%M')}
  </div>

</div>
</body>
</html>"""

with open(OUTPUT, "w", encoding="utf-8") as f:
    f.write(html)
print(f"[HTML] 进度看板 → {OUTPUT}")
print(f"       知识点: {total_kps}  |  平均掌握度: {avg_mastery:.0%}  |  到期复习: {due_count}")
print(f"       练习次数: {len(sessions)}  |  本周: {week_sessions}")
