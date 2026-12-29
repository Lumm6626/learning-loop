# -*- coding: utf-8 -*-
"""📝 批改记录模块 —— 把「手工批改结果」变成可长期追踪的档案

设计原则
--------
用户是**手工批改**的（打印出来做，对着答案批），系统不猜、不自动判分。
批改完只要说一句「第 1、3 题错，其余对」，就能落成结构化记录：

  03_练习题/<日期>/练习题_<ts>_答案.json      ← 标准答案（出题时生成）
        ↓  record()
  03_练习题/<日期>/答题记录/批改结果_<ts>.json ← 单次批改（含题目/答案/对错）
  学习档案/答题历史.jsonl                     ← 全量追加（一行一次，永久保留）
  学习档案/学习档案.md                        ← 自动汇总（人 / agent 都能读）

批改标记写法（CLI / 看板都支持）
--------------------------------
  "1:错,2:对,3-5:对,6:部分"      ← 最简单
  {"1": "错", "2": true}          ← dict
  [{"question": "第1题", "correct": false, "note": "符号错"}]   ← 结构化

对 / 正 / ✓ / true / 1 / ok   → 正确
错 / 误 / ✗ / false / 0       → 错误
部分 / 半对 / 半              → 部分正确（统计里算错，但单独标记）
"""

import json
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PRACTICE_DIR = BASE / "03_练习题"
ARCHIVE_DIR = BASE / "学习档案"

ANSWER_RE = re.compile(r"练习题_(\d{8}_\d{4})_答案\.json$")
TRUE_WORDS = {"对", "正确", "对啦", "✓", "√", "true", "1", "ok", "yes", "y", "会"}
FALSE_WORDS = {"错", "错误", "✗", "×", "x", "false", "0", "no", "n", "不会"}
PARTIAL_WORDS = {"部分", "半对", "半", "partial", "不完整", "漏解"}


# ==================== 工具 ====================

def qnum(value) -> int:
    """从 '1' / '第1题' / '1题' / '第01题' 里抠出题号"""
    m = re.search(r"\d+", str(value or ""))
    return int(m.group(0)) if m else 0


def norm_qid(value) -> str:
    """统一成 '第N题'"""
    n = qnum(value)
    return f"第{n}题" if n else str(value or "").strip()


def _flag(value):
    """判分标记 → (correct: bool, partial: bool)"""
    s = str(value).strip().lower()
    if s in PARTIAL_WORDS:
        return False, True
    if s in TRUE_WORDS:
        return True, False
    if s in FALSE_WORDS:
        return False, False
    # 兜底：以「对」开头 / 含「正」算对
    if s.startswith("对") or "正确" in s:
        return True, False
    return False, False


# ==================== 练习题 / 答案 ====================

def list_attempts(date_str: str) -> list:
    """某日期下的所有练习套次（按 ts 正序）"""
    d = PRACTICE_DIR / date_str
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob("练习题_*_答案.json")):
        m = ANSWER_RE.search(f.name)
        if not m:
            continue
        ts = m.group(1)
        rec = d / "答题记录" / f"批改结果_{ts}.json"
        out.append({
            "ts": ts,
            "answer_file": f,
            "graded": rec.exists(),
            "grade_file": rec if rec.exists() else None,
        })
    return sorted(out, key=lambda x: x["ts"])


def latest_attempt(date_str: str):
    items = list_attempts(date_str)
    return items[-1] if items else None


def load_answers(date_str: str, ts: str = "") -> dict:
    """读某套练习的标准答案 {'第N题': {...}}"""
    if not ts:
        a = latest_attempt(date_str)
        if not a:
            return {}
        ts = a["ts"]
    p = PRACTICE_DIR / date_str / f"练习题_{ts}_答案.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def practice_questions(date_str: str, ts: str = "") -> list:
    """给看板/CLI 用的题目清单（含标准答案）"""
    ans = load_answers(date_str, ts)
    if not ans:
        return []
    rows = []
    for key in sorted(ans, key=qnum):
        item = ans[key] or {}
        rows.append({
            "qid": key,
            "content": item.get("content", ""),
            "answer": item.get("answer", ""),
            "target": item.get("target", ""),
        })
    return rows


# ==================== 批改标记解析 ====================

def parse_marks(marks, answer_map: dict) -> list:
    """把各种写法的批改标记转成 details 列表"""
    raw = []   # [(qid, correct, partial, note)]

    def _one(qid, value):
        correct, partial = _flag(value)
        raw.append((norm_qid(qid), correct, partial, ""))

    if isinstance(marks, dict):
        for k, v in marks.items():
            _one(k, v)
    elif isinstance(marks, (list, tuple)):
        for item in marks:
            if isinstance(item, dict):
                qid = item.get("question") or item.get("qid") or item.get("id")
                if item.get("correct") is not None:
                    correct = bool(item["correct"])
                    partial = bool(item.get("partial"))
                else:
                    correct, partial = _flag(item.get("mark") or item.get("result") or "")
                raw.append((norm_qid(qid), correct, partial, str(item.get("note") or "")))
            else:
                # 纯题号（int / "第3题"）默认当「对」
                _one(item, "对")
    elif isinstance(marks, str):
        for chunk in re.split(r"[,，;；\n]+", marks):
            chunk = chunk.strip()
            if not chunk:
                continue
            m = re.match(r"^(?:第)?(\d+)(?:\s*[-~到至]\s*(?:第)?(\d+))?\s*题?\s*[:：=]?\s*(.+)$", chunk)
            if m:
                lo = int(m.group(1))
                hi = int(m.group(2)) if m.group(2) else lo
                mark = m.group(3).strip()
                for n in range(min(lo, hi), max(lo, hi) + 1):
                    _one(n, mark)
            else:
                m2 = re.match(r"^(?:第)?(\d+)", chunk)
                if m2:
                    _one(m2.group(1), "对")

    details = []
    for qid, correct, partial, note in raw:
        item = answer_map.get(qid) or {}
        details.append({
            "question": qid,
            "correct": correct,
            "partial": partial,
            "note": note,
            "target": item.get("target", ""),
            "content": item.get("content", ""),
            "answer": item.get("answer", ""),
        })
    details.sort(key=lambda d: qnum(d["question"]))
    return details


# ==================== 记录一次批改 ====================

def record(date_str: str, marks, attempt: str = "", note: str = "",
           by: str = "用户") -> dict:
    """记录一次批改，返回统计结果

    返回 {"ok": bool, "error": str, "file": Path, "total": n, "correct": k,
          "partial": p, "score": float, "details": [...], "wrong": [...]}
    """
    a = None
    if attempt:
        for it in list_attempts(date_str):
            if it["ts"] == attempt:
                a = it
                break
    if a is None:
        a = latest_attempt(date_str)
    if a is None:
        return {"ok": False, "error": f"{date_str} 还没有练习题，先出题再批改"}

    ts = a["ts"]
    answer_map = load_answers(date_str, ts)
    details = parse_marks(marks, answer_map)
    if not details:
        return {"ok": False, "error": "没解析出批改标记（示例：1:错,2:对,3-5:对）"}

    # 只批改了一部分也允许：total 记为这套练习的总题数
    total = max(len(answer_map), len(details))
    correct = sum(1 for d in details if d["correct"])
    partial = sum(1 for d in details if d.get("partial"))
    score = round(correct / total, 4) if total else 0.0

    out_dir = PRACTICE_DIR / date_str / "答题记录"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"批改结果_{ts}.json"
    seq = 2
    while target.exists():
        target = out_dir / f"批改结果_{ts}_{seq}.json"
        seq += 1

    payload = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": date_str,
        "attempt": ts,
        "by": by,
        "note": note,
        "total": total,
        "correct": correct,
        "partial": partial,
        "score": score,
        "details": details,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                      encoding="utf-8")

    _append_history(payload)
    rebuild_archive()

    return {
        "ok": True,
        "file": target,
        "total": total,
        "correct": correct,
        "partial": partial,
        "score": score,
        "details": details,
        "wrong": [d for d in details if not d["correct"]],
        "attempt": ts,
    }


def _append_history(payload: dict):
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    line = {
        "timestamp": payload["timestamp"],
        "date": payload["date"],
        "attempt": payload["attempt"],
        "total": payload["total"],
        "correct": payload["correct"],
        "partial": payload["partial"],
        "score": payload["score"],
        "wrong": [d["question"] for d in payload["details"] if not d["correct"]],
        "note": payload.get("note", ""),
    }
    path = ARCHIVE_DIR / "答题历史.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


# ==================== 汇总 ====================

def all_grade_files() -> list:
    """全场所有批改记录，按时间正序：[(date, path)]"""
    out = []
    if not PRACTICE_DIR.is_dir():
        return out
    for d in sorted(PRACTICE_DIR.iterdir()):
        if not d.is_dir():
            continue
        rec_dir = d / "答题记录"
        if not rec_dir.is_dir():
            continue
        for f in sorted(rec_dir.glob("批改结果_*.json")):
            out.append((d.name, f))
    return out


def load_grade_file(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def load_attempts(date_str: str) -> list:
    """某日期所有批改记录（解析后）"""
    rec_dir = PRACTICE_DIR / date_str / "答题记录"
    if not rec_dir.is_dir():
        return []
    out = []
    for f in sorted(rec_dir.glob("批改结果_*.json")):
        data = load_grade_file(f)
        if data:
            data.setdefault("date", date_str)
            data["_file"] = f
            out.append(data)
    return out


def _norm_target(s: str) -> str:
    s = re.sub(r"\s+", "", str(s or ""))
    return s[:60]


def rebuild_archive() -> Path:
    """根据所有批改记录重写 学习档案.md + 错题统计.json"""
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    records = []
    for date_str, f in all_grade_files():
        data = load_grade_file(f)
        if data:
            data.setdefault("date", date_str)
            records.append(data)

    stat = {"updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "attempts": len(records), "questions": 0, "correct": 0,
            "by_target": {}, "timeline": []}
    for r in records:
        total = int(r.get("total") or 0)
        correct = int(r.get("correct") or 0)
        stat["questions"] += total
        stat["correct"] += correct
        stat["timeline"].append({
            "date": r.get("date", ""),
            "timestamp": r.get("timestamp", ""),
            "correct": correct,
            "total": total,
            "score": r.get("score", 0),
        })
        for d in r.get("details") or []:
            key = _norm_target(d.get("target")) or d.get("question", "")
            slot = stat["by_target"].setdefault(key, {"wrong": 0, "total": 0})
            slot["total"] += 1
            if not d.get("correct"):
                slot["wrong"] += 1

    (ARCHIVE_DIR / "错题统计.json").write_text(
        json.dumps(stat, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 人 / agent 可读的档案 ----
    lines = ["# 学习档案", "",
             f"更新时间：{stat['updated_at']}",
             f"累计批改：{stat['attempts']} 次｜题量 {stat['questions']} 题"
             f"｜答对 {stat['correct']} 题", ""]
    if stat["questions"]:
        rate = stat["correct"] / stat["questions"]
        lines.append(f"总正确率：**{rate:.0%}**")
    lines.append("")
    lines += ["## 最近 8 次批改", "", "| 日期 | 时间 | 对/总 | 正确率 |", "|---|---|---|---|"]
    for t in stat["timeline"][-8:]:
        lines.append(f"| {t['date']} | {t['timestamp'][-8:-3] or '—'} "
                     f"| {t['correct']}/{t['total']} | {t['score']:.0%} |")
    lines.append("")
    weak = sorted(stat["by_target"].items(), key=lambda kv: -kv[1]["wrong"])
    weak = [(k, v) for k, v in weak if v["wrong"] > 0][:12]
    lines += ["## 最常错的知识点（累计）", ""]
    if weak:
        for k, v in weak:
            lines.append(f"- **{v['wrong']} 错 / {v['total']} 题** — {k[:70]}")
    else:
        lines.append("- （暂无错误记录）")
    lines.append("")
    lines += ["## 用法提示", "",
              "- 手工批改后在看板点「📝 录入批改」，或让 agent 用 `scripts/record_grade.py` 记录",
              "- 隔一段时间点「♻️ 扫描重复错题」，把反复错的题整理出来专项再练",
              "- 本文件每次记录后自动重写，可直接给 agent 读作学情背景", ""]

    md = ARCHIVE_DIR / "学习档案.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    return md


if __name__ == "__main__":
    print("批改记录模块。命令行入口请用: python scripts/record_grade.py --help")
    md = rebuild_archive()
    print(f"档案已重建 → {md}")
