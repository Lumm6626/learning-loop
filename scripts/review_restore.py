# -*- coding: utf-8 -*-
"""把审阅后压平的数学文本还原成 LaTeX，并重新生成被改题目的答案/解析

用法:
  python scripts/review_restore.py restore          # 步骤1: LaTeX 还原（调用 AI）
  python scripts/review_restore.py answers          # 步骤2: 重生成答案/解析（调用 AI）
  python scripts/review_restore.py finalize         # 步骤3: 写出最终 JSON
"""
import sys
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent.parent
IN = BASE / "_reviewed_questions.json"
OUT = BASE / "_reviewed_final.json"
sys.path.insert(0, str(BASE / "scripts"))
from llm_provider import make_client, get_model  # noqa: E402

RESTORE_PROMPT = """你是数学题整理助手。同一道题有两个版本：

【旧版（含 LaTeX 公式）】
{old}

【用户修订后的最终版（公式被压平显示，如 "13÷59÷79+13" 实际是 1/3÷5/9÷7/9+1/3，"A.19" 实际是 A. 1/9）】
{new}

请输出这道题的最终版，要求：
1. 严格保留用户修订版的内容和修改意图（用户新增/删除/改写的部分都要体现，不要加回旧版里已被删掉的内容）
2. 所有数学式用 $...$ LaTeX 正确表示：分数 \\frac{{a}}{{b}}、乘号 \\times、除号 \\div、绝对值 \\left|...\\right|
3. 数字归属参考旧版判断（旧版里是 \\frac{{1}}{{9}} 的，新版 "19" 就是 1/9；旧版里是 23 的，新版 "23" 就是 23）
4. 只输出最终题目文本，不要任何解释、不要引号
"""

ANSWER_PROMPT = """你是初中数学老师。学生这道错题：

【题目】
{question}

请给出：
1. 正确答案（简洁，LaTeX）
2. 解题步骤（3~5 步，每步一行，LaTeX）
3. 错因分析（2~3 句，结合学生"不会做"的情况）
4. 重点思路（1 句口诀式总结）

只输出 JSON（不要 markdown 代码块）：
{{"correct_answer":"...","steps":["...","..."],"analysis":"...","takeaway":"..."}}
"""


def flatten_latex(s: str) -> str:
    t = s.replace("$", "")
    while "\\frac" in t:
        t = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1\2", t)
    for a, b in [("\\dfrac", ""), ("\\tfrac", ""), ("\\left", ""), ("\\right", ""),
                 ("\\times", "×"), ("\\cdot", "·"), ("\\div", "÷"),
                 ("\\ldots", "⋯"), ("\\cdots", "⋯"), ("\\le", "≤"), ("\\ge", "≥"),
                 ("\\ne", "≠"), ("\\pm", "±"), ("\\infty", "∞"),
                 ("\\underbrace", ""), ("\\overline", ""), ("\\sqrt", ""),
                 ("\\text", ""), ("\\qquad", " "), ("\\quad", " "),
                 ("\\,", ""), ("\\;", ""), ("\\ ", ""), ("\\", ""),
                 ("{", ""), ("}", ""), ("_", ""), ("^", ""),
                 ("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")]:
        t = t.replace(a, b)
    return re.sub(r"\s+", "", t)


def extract_json(text: str):
    s = text[text.index("{"): text.rindex("}") + 1] if "{" in text else text
    return json.loads(s)


def main():
    if len(sys.argv) < 2:
        print("用法: review_restore.py restore|answers|finalize")
        return
    step = sys.argv[1]
    qs = json.loads(IN.read_text(encoding="utf-8"))
    changed = [q for q in qs if q.get("_review_changed")]
    print(f"共 {len(qs)} 道，修订过 {len(changed)} 道")

    if step == "restore":
        cli = make_client(vision=False)
        model = get_model(vision=False)
        for i, q in enumerate(changed, 1):
            old_txt = q.get("_review_old_text", "")
            new_txt = q.get("question_text", "")
            if not old_txt.strip() or not new_txt.strip():
                q["_final_text"] = new_txt
                continue
            r = cli.chat.completions.create(
                model=model, max_tokens=1200, timeout=180,
                messages=[{"role": "user", "content":
                           RESTORE_PROMPT.format(old=old_txt, new=new_txt)}])
            out = (r.choices[0].message.content or "").strip()
            q["_final_text"] = out
            print(f"  [{q['_review_seq']:>3}] {new_txt[:28]:<30} → {out[:50]}")
        IN.write_text(json.dumps(qs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("✅ restore 完成")

    elif step == "answers":
        cli = make_client(vision=False)
        model = get_model(vision=False)
        for i, q in enumerate(changed, 1):
            final = q.get("_final_text") or q.get("question_text", "")
            if not final.strip():
                q["_need_answer"] = False
                continue
            old_txt = q.get("_review_old_text", "")
            sim = SequenceMatcher(None, flatten_latex(old_txt),
                                  flatten_latex(final), autojunk=False).ratio()
            q["_similarity"] = round(sim, 3)
            if sim >= 0.95:
                q["_need_answer"] = False  # 内容没实质变化，沿用旧答案
                print(f"  [{q['_review_seq']:>3}] 相似 {sim:.2f} → 沿用旧答案")
                continue
            r = cli.chat.completions.create(
                model=model, max_tokens=900, timeout=180,
                messages=[{"role": "user", "content":
                           ANSWER_PROMPT.format(question=final)}])
            try:
                d = extract_json(r.choices[0].message.content or "")
                q["correct_answer"] = d.get("correct_answer", q.get("correct_answer", ""))
                q["steps"] = d.get("steps", q.get("steps", []))
                q["analysis"] = d.get("analysis", q.get("analysis", ""))
                q["takeaway"] = d.get("takeaway", q.get("takeaway", ""))
                q["_need_answer"] = True
                print(f"  [{q['_review_seq']:>3}] 相似 {sim:.2f} → 已重生成答案: {d.get('correct_answer','')[:40]}")
            except Exception as e:
                q["_need_answer"] = True
                print(f"  [{q['_review_seq']:>3}] ⚠️ 答案解析失败: {e}")
        IN.write_text(json.dumps(qs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("✅ answers 完成")

    elif step == "finalize":
        out = []
        for q in qs:
            q2 = dict(q)
            if q.get("_review_changed"):
                q2["question_text"] = q.get("_final_text") or q.get("question_text", "")
            if not (q2.get("question_text") or "").strip():
                continue  # 用户在审阅中删空的题 → 不输出
            for k in ("_review_seq", "_review_changed", "_review_old_text",
                      "_final_text", "_need_answer", "_similarity"):
                q2.pop(k, None)
            out.append(q2)
        payload = {"generated_at": "review-applied", "total_questions": len(out),
                   "questions": out}
        OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(f"✅ finalize → {OUT}  ({len(out)} 道)")


if __name__ == "__main__":
    main()
