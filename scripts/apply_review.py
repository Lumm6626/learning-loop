# -*- coding: utf-8 -*-
"""把用户在 Word 审阅模式下改过的错题集解析成结构化数据

用法: python scripts/apply_review.py <审阅后docx> <原JSON> [-o 输出json]

只读取审阅文件，绝不修改它。输出中间结果供人工检查。
"""
import sys
import json
import re
import zipfile
from difflib import SequenceMatcher
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HEADER_RE = re.compile(r"^(\d+)、\s*（原题号.*?｜图：(.+?)）\s*$")
TITLE_RE = re.compile(r"^(\d+)、\s*(?!（)(.+)$")


# ---------------- docx 解析 ----------------
def para_info(p_xml):
    """段落 → (最终文本, 是否含修订, 是否含图)"""
    out, has_edit, has_fig = [], False, False
    depth_ins = depth_del = 0
    for m in re.finditer(
        r"<w:ins\b|</w:ins>|<w:del\b|</w:del>|"
        r"<w:t[ >][^<]*</w:t>|<w:delText[^>]*>[^<]*</w:delText>|"
        r"<m:t[ >][^<]*</m:t>|<w:drawing\b|<w:pict\b", p_xml):
        s = m.group(0)
        if s == "<w:ins":
            depth_ins += 1
            has_edit = True
        elif s == "</w:ins>":
            depth_ins -= 1
        elif s == "<w:del":
            depth_del += 1
            has_edit = True
        elif s == "</w:del>":
            depth_del -= 1
        elif s in ("<w:drawing", "<w:pict"):
            has_fig = True
            if not depth_del:
                out.append("【图】")
        else:
            txt = re.sub(r"<[^>]+>", "", s)
            if txt and not depth_del:
                out.append(txt)
    text = re.sub(r"\s+", " ", "".join(out)).strip()
    return text, has_edit, has_fig


def parse_docx(path: Path):
    with zipfile.ZipFile(path) as z:
        dx = z.read("word/document.xml").decode("utf-8", "replace")
    paras = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", dx, re.S):
        t, he, hf = para_info(p)
        if t or he or hf:
            paras.append({"text": t, "edit": he, "fig": hf})
    return paras


# ---------------- 文本合并（保留 LaTeX） ----------------
def flatten_latex(s: str) -> str:
    """把 LaTeX 公式压平成和 docx 线性渲染一致的样子，只用于比较"""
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
    return t


def _tokens_orig(s: str):
    """原始 LaTeX 文本 → token 列表（公式整段成一个 token）"""
    toks = []
    for m in re.finditer(r"(\$[^$]+\$)|(\s+)|([^\s$]+)", s):
        if m.group(1):
            toks.append(("m", m.group(1)))
        elif m.group(2):
            toks.append(("w", " "))
        else:
            toks.append(("t", m.group(3)))
    return toks


def _tokens_plain(s: str):
    """用户最终文本 → token 列表"""
    toks = []
    for m in re.finditer(r"(\s+)|([^\s]+)", s):
        if m.group(1):
            toks.append(("w", " "))
        else:
            toks.append(("t", m.group(2)))
    return toks


def _flat(tok):
    kind, val = tok
    if kind == "m":
        return flatten_latex(val)
    if kind == "w":
        return " "
    return val


def merge_text(orig_latex: str, user_final: str) -> str:
    """原始 LaTeX 文本 + 用户修订后文本 → 合并结果（未动部分保留 LaTeX）"""
    if not user_final.strip():
        return ""
    a = _tokens_orig(orig_latex)
    b = _tokens_plain(user_final)
    fa = [_flat(t) for t in a]
    fb = [_flat(t) for t in b]
    sm = SequenceMatcher(None, fa, fb, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append("".join(v for _, v in a[i1:i2]))
        elif tag in ("insert", "replace"):
            out.append("".join(v for _, v in b[j1:j2]))
        # delete: 丢弃
    # 合并空格：w token 原文是 " "，连接时自然保留
    merged = "".join(out)
    merged = re.sub(r"[ \t]+", " ", merged)
    return merged.strip()


# ---------------- 主体 ----------------
def main():

    args = sys.argv[1:]
    out_path = Path("_reviewed_questions.json")
    if "-o" in args:
        out_path = Path(args[args.index("-o") + 1])
    reviewed = Path(args[0])
    src_json = Path(args[1])

    paras = parse_docx(reviewed)
    data = json.loads(src_json.read_text(encoding="utf-8"))
    old_qs = data["questions"]

    # 第一遍：找所有 header（N、（原题号...））
    headers = []  # (par_idx, seq, image)
    for i, p in enumerate(paras):
        m = HEADER_RE.match(p["text"])
        if m:
            headers.append((i, int(m.group(1)), m.group(2).strip()))

    # 组装
    finals = []  # {seq, image, body:[(text,is_title)], edit, fig}
    q_by_seq = {h[1]: None for h in headers}
    for hi, (pi, seq, img) in enumerate(headers):
        end = headers[hi + 1][0] if hi + 1 < len(headers) else len(paras)
        body = []
        edit = paras[pi]["edit"]
        fig = paras[pi]["fig"]
        for j in range(pi + 1, end):
            pj = paras[j]
            edit = edit or pj["edit"]
            fig = fig or pj["fig"]
            if not pj["text"]:
                continue
            m = TITLE_RE.match(pj["text"])
            if m and int(m.group(1)) != seq:
                continue  # 属于别的题（前置标题或独立新题），不并入本题
            if m:
                body.append((m.group(2).strip(), True))  # 用户插入的带编号标题
            else:
                body.append((pj["text"], False))
        finals.append({"seq": seq, "image": img, "body": body, "edit": edit, "fig": fig})
        q_by_seq[seq] = len(finals) - 1

    # 前置标题（出现在 header 之前、编号等于下一题的）→ 前插到对应题
    for i, p in enumerate(paras):
        m = TITLE_RE.match(p["text"])
        if not m or HEADER_RE.match(p["text"]):
            continue
        seq = int(m.group(1))
        nxt = next((h for h in headers if h[0] > i), None)
        if nxt and nxt[1] == seq:
            f = finals[q_by_seq[seq]]
            f["body"].insert(0, (m.group(2).strip(), True))
            f["edit"] = True
            continue

    # 独立标题（如 38、四个连续奇数…；原 header 被删 → 自成新题）
    for i, p in enumerate(paras):
        m = TITLE_RE.match(p["text"])
        if not m or HEADER_RE.match(p["text"]):
            continue
        seq = int(m.group(1))
        if seq in q_by_seq and q_by_seq[seq] is not None:
            continue
        # 找这个标题后面到下一个 header 为止的内容
        end = next((h[0] for h in headers if h[0] > i), len(paras))
        body = [(m.group(2).strip(), True)]
        edit = p["edit"]
        fig = p["fig"]
        for j in range(i + 1, end):
            pj = paras[j]
            if HEADER_RE.match(pj["text"]):
                break
            edit = edit or pj["edit"]
            fig = fig or pj["fig"]
            body.append((pj["text"], False))
        old_img = ""
        if 1 <= seq <= len(old_qs):
            old_img = old_qs[seq - 1].get("_source_image", "")
        finals.append({"seq": seq, "image": old_img, "body": body,
                       "edit": True, "fig": fig, "standalone": True})

    finals.sort(key=lambda f: f["seq"])

    # 合并文本
    result = []
    changed = []
    deleted = []
    for f in finals:
        old = old_qs[f["seq"] - 1] if 1 <= f["seq"] <= len(old_qs) else None
        if old is None:
            old = {}
        user_text = "\n".join(t for t, _ in f["body"] if t != "【图】").strip()
        if f.get("edit"):
            if old.get("question_text"):
                flat_old = flatten_latex(old["question_text"])
                flat_new = re.sub(r"\s+", "", user_text)
                sim = SequenceMatcher(None, flat_old, flat_new, autojunk=False).ratio()
                if sim >= 0.92:
                    new_text = old["question_text"]  # 内容一致，保留 LaTeX
                else:
                    new_text = merge_text(old.get("question_text", ""), user_text)
            else:
                new_text = merge_text("", user_text)
        else:
            new_text = old.get("question_text", "") or user_text
        q = dict(old)
        q["question_number"] = old.get("question_number")
        q["question_text"] = new_text
        q["_source_image"] = f["image"] or old.get("_source_image", "")
        q["_review_seq"] = f["seq"]
        q["_review_changed"] = f["edit"]
        q["_review_old_text"] = old.get("question_text", "")
        if f["fig"] and (old.get("has_diagram") or old.get("crop")):
            q["has_diagram"] = True
        result.append(q)
        if f["edit"]:
            changed.append(f["seq"])
        if old and not f.get("edit"):
            pass
    dropped = [i + 1 for i in range(len(old_qs))
               if i + 1 not in {f["seq"] for f in finals}]
    deleted = dropped

    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"原 {len(old_qs)} 道 → 最终 {len(result)} 道")
    print(f"  删掉的题号: {deleted}")
    print(f"  有修订的题号: {changed}")
    print(f"  独立新题: {[f['seq'] for f in finals if f.get('standalone')]}")
    print(f"  空题干题号: {[q['_review_seq'] for q in result if not q['question_text'].strip()]}")
    print(f"\n中间结果 → {out_path}")
    print("\n=== 有修订的题（新旧对比）===")
    for q in result:
        if not q["_review_changed"]:
            continue
        old_txt = ""
        if 1 <= q["_review_seq"] <= len(old_qs):
            old_txt = old_qs[q["_review_seq"] - 1].get("question_text", "")
        print(f"\n[{q['_review_seq']}] {q.get('question_number')} | {q['_source_image']}")
        print(f"  旧: {old_txt[:70]}")
        print(f"  新: {q['question_text'][:70]}")


if __name__ == "__main__":
    main()
