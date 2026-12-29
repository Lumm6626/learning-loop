# -*- coding: utf-8 -*-
"""♻️ 重复错题 —— 把「隔一段时间又错」的题捞出来专项再练

数据来源：03_练习题/*/答题记录/批改结果_*.json（所有批改记录，永久累积）

用法:
  python scripts/repeat_mistakes.py scan                # 扫描重复错题 → 出报告
  python scripts/repeat_mistakes.py scan --min 3        # 只挑错 ≥3 次的
  python scripts/repeat_mistakes.py drill --count 5     # 用重复错题再出一套练习
  python scripts/repeat_mistakes.py history             # 全部批改时间线

产物:
  学习档案/重复错题.json                 ← 扫描结果（结构化，看板读这个）
  学习档案/重复错题_<时间>.md            ← 人看的报告
  03_练习题/重复错题/练习题_<ts>.docx    ← drill 生成的专项练习
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from difflib import SequenceMatcher

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent.parent
PRACTICE_DIR = BASE / "03_练习题"
ARCHIVE_DIR = BASE / "学习档案"
REPEAT_DIR_NAME = "重复错题"
SIM_THRESHOLD = 0.82          # 题干/知识点相似度阈值（同一题判定）
MIN_COUNT = 2                 # 默认：错 ≥2 次算「重复出错」

sys.path.insert(0, str(BASE / "scripts"))
import grading as G  # noqa: E402


def _norm(s: str) -> str:
    return __import__("re").sub(r"[\s，。；：、,.;:()（）\[\]【】\"'`]+", "",
                                str(s or "")).lower()


def collect_failures() -> list:
    """所有批改记录里的错题 → 扁平列表"""
    out = []
    for date_str, path in G.all_grade_files():
        rec = G.load_grade_file(path)
        if not rec:
            continue
        for d in rec.get("details") or []:
            if d.get("correct"):
                continue
            content = (d.get("content") or "").strip()
            target = (d.get("target") or "").strip()
            out.append({
                "date": rec.get("date", date_str),
                "attempt": rec.get("attempt", ""),
                "timestamp": rec.get("timestamp", ""),
                "question": d.get("question", ""),
                "partial": bool(d.get("partial")),
                "note": d.get("note", ""),
                "content": content,
                "target": target,
                "answer": d.get("answer", ""),
                "label": content if len(_norm(content)) >= 8 else target,
            })
    return out


def cluster(failures: list) -> list:
    """把同一题 / 同一题目反覆错聚成一簇"""
    clusters = []
    for f in failures:
        key = _norm(f["label"]) or _norm(f["target"])
        if not key:
            continue
        hit = None
        for c in clusters:
            if key == c["key"] or (len(key) > 6 and len(c["key"]) > 6 and
                                   SequenceMatcher(None, key, c["key"],
                                                   autojunk=False).ratio() >= SIM_THRESHOLD):
                hit = c
                break
        if hit is None:
            clusters.append({"key": key, "items": [f]})
        else:
            hit["items"].append(f)

    result = []
    for c in clusters:
        items = c["items"]
        dates = sorted({i["date"] for i in items})
        best = max(items, key=lambda i: len(i["content"]))
        result.append({
            "label": (best["content"] or best["target"])[:300],
            "target": best["target"][:200],
            "answer": best["answer"][:400],
            "wrong_count": len(items),
            "dates": dates,
            "date_count": len(dates),
            "partial_only": all(i["partial"] for i in items),
            "last_wrong": max((i["timestamp"] for i in items), default=""),
            "occurrences": [{"date": i["date"], "question": i["question"],
                             "partial": i["partial"], "note": i["note"]}
                            for i in items],
        })
    result.sort(key=lambda r: (-r["wrong_count"], -r["date_count"], r["last_wrong"]))
    return result


def write_report(repeated: list, all_clusters: list, min_count: int) -> dict:
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    payload = {
        "scanned_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "min_count": min_count,
        "repeated_count": len(repeated),
        "repeated": repeated,
        "single_errors": [c for c in all_clusters if c["wrong_count"] < min_count][:30],
    }
    (ARCHIVE_DIR / "重复错题.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 重复错题报告", "",
             f"扫描时间：{payload['scanned_at']}",
             f"判定标准：同一题 / 同一考点累计错 ≥ {min_count} 次",
             f"命中：**{len(repeated)} 条**", ""]
    if repeated:
        lines += ["| # | 错次 | 涉及日期 | 题目 / 考点 |", "|---|---|---|---|"]
        for i, r in enumerate(repeated, 1):
            label = r["label"].replace("\n", " ").replace("|", "/")[:60]
            lines.append(f"| {i} | {r['wrong_count']} | {', '.join(r['dates'])} | {label} |")
        lines.append("")
        for i, r in enumerate(repeated, 1):
            lines += [f"## {i}. 错 {r['wrong_count']} 次（{', '.join(r['dates'])}）", ""]
            if r["target"]:
                lines += [f"**考点**：{r['target']}", ""]
            lines += [f"**题目**：{r['label']}", ""]
            if r["answer"]:
                lines += [f"**正确答案**：{r['answer']}", ""]
            if r["partial_only"]:
                lines += ["（每次都只是「部分对」，说明方法会但步骤/分类讨论漏项）", ""]
            lines += ["---", ""]
    else:
        lines += ["（还没有累计错 ≥2 次的题，或批改记录还不够）", ""]

    lines += ["## 下一步", "",
              "```bash",
              "python scripts/repeat_mistakes.py drill --count 5   # 用这些题再出一套专项练习",
              "```", ""]
    md = ARCHIVE_DIR / f"重复错题_{ts}.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    payload["report"] = str(md)
    return payload


def scan(min_count: int = MIN_COUNT, quiet: bool = False) -> dict:
    failures = collect_failures()
    clusters = cluster(failures)
    repeated = [c for c in clusters if c["wrong_count"] >= min_count]
    payload = write_report(repeated, clusters, min_count)

    if not quiet:
        print("♻️ 重复错题扫描")
        print("=" * 68)
        print(f"  批改记录错题 {len(failures)} 条 → 聚成 {len(clusters)} 个题目/考点")
        print(f"  累计错 ≥{min_count} 次：{len(repeated)} 条")
        print("=" * 68)
        for i, r in enumerate(repeated[:15], 1):
            print(f"  [{i}] 错 {r['wrong_count']} 次 · {', '.join(r['dates'])}")
            print(f"      {r['label'][:76]}")
            if r["target"]:
                print(f"      🎯 {r['target'][:70]}")
        if len(repeated) > 15:
            print(f"      … 还有 {len(repeated) - 15} 条")
        if not repeated:
            print("  （暂时没有重复出错的题，继续保持）")
        print()
        print(f"  报告 → {payload['report']}")
        print(f"  下一步：python scripts/repeat_mistakes.py drill --count 5")
    return payload


def drill(count: int = 5, min_count: int = MIN_COUNT) -> int:
    """用重复错题再出一套练习"""
    payload = scan(min_count=min_count, quiet=True)
    repeated = payload.get("repeated") or []
    if not repeated:
        print(f"没有累计错 ≥{min_count} 次的题，先不生成专项练习")
        return 1

    mistakes = []
    for r in repeated[:max(count, 1) * 2]:
        mistakes.append({
            "question_text": r["label"],
            "wrong_answer": "（已错 %d 次）" % r["wrong_count"],
            "correct_answer": r["answer"],
            "analysis": "该考点反复出错：%s" % (r["target"] or r["label"][:80]),
            "takeaway": r["target"],
        })

    sys.path.insert(0, str(BASE / "scripts"))
    import pipeline as PL
    from llm_provider import make_client, get_model

    print(f"♻️ 用 {len(mistakes)} 条重复错题出 {count} 道专项练习…")
    try:
        client = make_client()
        model = get_model(vision=False)
    except Exception as e:
        print(f"  ❌ AI 初始化失败: {e}")
        return 2

    questions = PL.generate_practice(mistakes, count, client, model)
    if not questions:
        print("  ❌ 出题失败（模型没返回可用 JSON）")
        return 3

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = PRACTICE_DIR / REPEAT_DIR_NAME
    p = PL.write_practice_docs(questions, out_dir, ts)

    # 记录这套题针对了哪些重复错题
    (out_dir / f"练习题_{ts}_重复来源.json").write_text(json.dumps({
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "based_on": [{"label": r["label"][:200], "target": r["target"][:120],
                      "wrong_count": r["wrong_count"]} for r in repeated],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  ✅ 专项练习 → {p['practice_md'].parent}")
    print(f"     练习题    : {(p['practice_docx'].name if p['practice_docx'].exists() else p['practice_md'].name)}")
    print(f"     答案与解析: {(p['answer_docx'].name if p['answer_docx'].exists() else p['answer_md'].name)}")
    print()
    for i, q in enumerate(questions, 1):
        print(f"   [{i}] {q.get('target','')} → {q.get('answer','')}")
    print()
    print(f"   批改后记录：python scripts/record_grade.py --date {REPEAT_DIR_NAME} --marks \"1:对,2:错\"")
    return 0


def history() -> int:
    rows = []
    for date_str, path in G.all_grade_files():
        rec = G.load_grade_file(path)
        if not rec:
            continue
        rows.append((rec.get("timestamp", ""), date_str, rec))
    if not rows:
        print("还没有任何批改记录")
        return 0
    rows.sort()
    print("📈 批改时间线")
    print("=" * 68)
    for ts, date_str, rec in rows:
        wrong = [d["question"] for d in rec.get("details", []) if not d.get("correct")]
        print(f"{ts}  {date_str:<12} {rec.get('correct')}/{rec.get('total')} "
              f"= {float(rec.get('score', 0)):.0%}   错: {'、'.join(wrong) or '无'}")
    total = sum(int(r["correct"]) for _, _, r in rows)
    qs = sum(int(r["total"]) for _, _, r in rows)
    print("=" * 68)
    print(f"累计 {len(rows)} 次批改，{total}/{qs} = {total / qs:.0%}" if qs else "")
    return 0


def main():
    ap = argparse.ArgumentParser(description="重复错题扫描 / 专项出题")
    sub = ap.add_subparsers(dest="cmd")
    p_scan = sub.add_parser("scan", help="扫描重复错题")
    p_scan.add_argument("--min", type=int, default=MIN_COUNT)
    p_drill = sub.add_parser("drill", help="用重复错题出专项练习")
    p_drill.add_argument("--count", type=int, default=5)
    p_drill.add_argument("--min", type=int, default=MIN_COUNT)
    sub.add_parser("history", help="批改时间线")
    args = ap.parse_args()

    if args.cmd == "drill":
        return drill(args.count, args.min)
    if args.cmd == "history":
        return history()
    scan(getattr(args, "min", MIN_COUNT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
