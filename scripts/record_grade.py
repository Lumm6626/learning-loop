# -*- coding: utf-8 -*-
"""📝 记录一次手工批改（agent / 命令行用）

用户是手工批改的。批改完把结果告诉 agent 或自己敲一条命令即可：

  # 最简：列出错题（其余默认算对）
  python scripts/record_grade.py --date 2026-12-04 --marks "1:错,3:错,7:部分"

  # 逐题写清楚
  python scripts/record_grade.py --date 2026-12-04 --marks "1-5:对,6:错,7:错,8-10:对"

  # 全部答对
  python scripts/record_grade.py --date 2026-12-04 --all-correct

  # 指定是哪一套练习（默认最新一套）
  python scripts/record_grade.py --date 2026-12-04 --attempt 20261204_1711 --marks "2:错"

  # 先看看题目清单，再决定怎么记
  python scripts/record_grade.py --date 2026-12-04 --list

  # 查看已有批改记录
  python scripts/record_grade.py --date 2026-12-04 --history
"""

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import grading as G  # noqa: E402


def cmd_list(date_str: str, attempt: str):
    rows = G.practice_questions(date_str, attempt)
    if not rows:
        print(f"❌ {date_str} 还没有练习题（先出题）")
        return 1
    print(f"📄 {date_str} 练习题（{len(rows)} 题）")
    print("=" * 70)
    for r in rows:
        print(f"[{r['qid']}] {r['content'][:100]}")
        if r["target"]:
            print(f"       🎯 {r['target'][:80]}")
    print("=" * 70)
    print("批改完成后记录：")
    print(f'  python scripts/record_grade.py --date {date_str} --marks "1:对,2:错"')
    return 0


def cmd_history(date_str: str):
    recs = G.load_attempts(date_str)
    if not recs:
        print(f"{date_str} 还没有批改记录")
        return 0
    print(f"📚 {date_str} 批改记录（{len(recs)} 次）")
    print("=" * 70)
    for r in recs:
        wrong = [d["question"] for d in r.get("details", []) if not d.get("correct")]
        print(f"{r.get('timestamp','?')}  第 {r.get('attempt','?')} 套  "
              f"{r.get('correct')}/{r.get('total')} = {float(r.get('score', 0)):.0%}")
        print(f"   错题: {'、'.join(wrong) if wrong else '（全对）'}")
        if r.get("note"):
            print(f"   备注: {r['note']}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="记录手工批改结果")
    ap.add_argument("--date", default="", help="项目日期 YYYY-MM-DD（默认今天）")
    ap.add_argument("--attempt", default="", help="练习套次 ts（默认最新一套）")
    ap.add_argument("--marks", default="", help='批改标记，如 "1:错,2:对,3-5:对"')
    ap.add_argument("--all-correct", action="store_true", help="全部答对")
    ap.add_argument("--note", default="", help="备注（错因观察等）")
    ap.add_argument("--by", default="用户", help="批改人")
    ap.add_argument("--list", action="store_true", help="只列出题目清单")
    ap.add_argument("--history", action="store_true", help="查看已有批改记录")
    ap.add_argument("--json", action="store_true", help="输出 JSON（给 agent 解析）")
    args = ap.parse_args()

    date_str = args.date or __import__("datetime").datetime.now().strftime("%Y-%m-%d")

    if args.list:
        return cmd_list(date_str, args.attempt)
    if args.history:
        return cmd_history(date_str)

    if args.all_correct:
        rows = G.practice_questions(date_str, args.attempt)
        if not rows:
            print(f"❌ {date_str} 还没有练习题（先出题）")
            return 1
        marks = {r["qid"]: "对" for r in rows}
    elif args.marks:
        marks = args.marks
    else:
        print("❌ 要么给 --marks，要么 --all-correct（先用 --list 看看题目）")
        return 1

    res = G.record(date_str, marks, attempt=args.attempt, note=args.note, by=args.by)
    if not res.get("ok"):
        print(f"❌ {res.get('error')}")
        return 1

    if args.json:
        print(json.dumps({
            "ok": True,
            "date": date_str,
            "attempt": res["attempt"],
            "total": res["total"],
            "correct": res["correct"],
            "partial": res["partial"],
            "score": res["score"],
            "wrong": [{"question": d["question"], "target": d["target"],
                       "answer": d["answer"]} for d in res["wrong"]],
            "file": str(res["file"]),
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"✅ 已记录：{date_str} / 第 {res['attempt']} 套")
    print(f"   正确 {res['correct']}/{res['total']} = {res['score']:.0%}"
          + (f"（部分对 {res['partial']} 题）" if res.get("partial") else ""))
    if res["wrong"]:
        print("   错题：")
        for d in res["wrong"]:
            tag = "（部分对）" if d.get("partial") else ""
            print(f"     · {d['question']}{tag}  🎯 {(d.get('target') or '')[:60]}")
            if d.get("answer"):
                print(f"       正确答案：{d['answer'][:90]}")
    else:
        print("   🎉 全对")
    print(f"   记录文件：{res['file']}")
    print(f"   📊 学习档案：{BASE / '学习档案' / '学习档案.md'}")
    print()
    print("   下一步：过段时间跑「重复错题扫描」")
    print("     python scripts/repeat_mistakes.py scan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
