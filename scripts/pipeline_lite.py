# -*- coding: utf-8 -*-
"""💡 低 token 错题图文整理（图 = 本地 CV 裁，文 = 模型只抄题干）

与 scripts/pipeline.py 的区别（token 省 ~70-85%）：
  ┌──────────────┬────────────────────────┬──────────────────────────┐
  │              │ pipeline.py（全流程）   │ pipeline_lite.py（本脚本） │
  ├──────────────┼────────────────────────┼──────────────────────────┤
  │ 送模型的图    │ 整页大图（21 页全送）    │ 只送红框裁剪小图            │
  │ 模型要输出    │ 题干+答案+步骤+错因+重点 │ 只要 题号/题干/学生答案     │
  │ 无红笔的页    │ 照样调用                │ 直接跳过（0 token）        │
  │ 答案解析      │ 每题都生成              │ 不生成，--solve N 按需补    │
  └──────────────┴────────────────────────┴──────────────────────────┘

用法:
  python scripts/pipeline_lite.py --date 2026-12-04          # 裁图 + 抄题干 + 出文档
  python scripts/pipeline_lite.py --date 2026-12-04 --dry    # 只裁图不调模型（0 token）
  python scripts/pipeline_lite.py --date 2026-12-04 --solve 3,7,12   # 只给这几题补答案解析
"""
import sys
import json
import argparse
import base64
import re
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import red_regions as RR          # noqa: E402
import pipeline as PL             # noqa: E402
from llm_provider import make_client, get_model, describe   # noqa: E402

MISTAKE_DIR = BASE / "02_错题文件"

# 只抄题干：输出极短，token 省在"不让模型写解析"
PROMPT_LITE = r"""图中是被红笔标记的一道（或几道）错题。请只输出 JSON 数组，不要任何解释：

[{"q":"题号（没有就填null）","t":"题干逐字抄录，数学用LaTeX：行内$...$、分式\frac{}{}；选项A.B.C.D.也要抄全","a":"学生手写的答案（没有写就填空字符串）","f":true或false}]

f = 这道题是否必须看图才能做（有几何图/数轴/表格/点阵就 true）。
规则：只抄图里有的字，不要解题、不要给正确答案、不要补全、不要输出解析。"""

PROMPT_SOLVE = r"""你是一位经验丰富的中学老师。下面是一道错题，请给出正确答案与讲解。

只输出 JSON（不要别的文字）：
{"ans":"正确答案（LaTeX）","steps":["步骤1","步骤2"],"why":"错因分析（一句话）","key":"重点思路（一句话）"}

题目：
%s

学生当时写的：%s"""


def _json_from(raw: str):
    """从模型输出里抠出 JSON（容忍 ```json 包裹与前后废话）"""
    raw = (raw or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S).strip()
    for pat in (r"\[[\s\S]*\]", r"\{[\s\S]*\}"):
        m = re.search(pat, raw)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        return obj if isinstance(obj, list) else [obj]
    return None


def _img_tokens_note(p: Path) -> str:
    from PIL import Image
    with Image.open(p) as im:
        return f"{im.width}x{im.height}"


def _call_vision(client, model: str, b64: str):
    """调视觉模型：先试关思考（token 省 ~50%），不行再降级普通调用

    实测 deepseek-v4.1-flash：开思考 out=524，关思考 out=72（同一张裁切图）。
    """
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": PROMPT_LITE},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]
    last = None
    for kw in ({"extra_body": {"thinking": {"type": "disabled"}}}, {}):
        try:
            return client.chat.completions.create(
                model=model, max_tokens=2500, temperature=0.1, timeout=200,
                messages=msgs, **kw)
        except (OSError, ValueError, RuntimeError) as e:
            last = e
    raise last


def run(date_str: str, dry: bool = False, max_pages: int = 0, src_dir: Path | None = None):
    src = src_dir or (MISTAKE_DIR / date_str)
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in PL.IMAGE_EXTS)
    if max_pages:
        files = files[:max_pages]

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    doc_dir = MISTAKE_DIR / date_str / "文档"
    fig_dir = doc_dir / "插图"
    fig_dir.mkdir(parents=True, exist_ok=True)

    print(f"📁 {src}  ｜ {len(files)} 页")
    print(f"🤖 {describe()}")

    client = None if dry else make_client(vision=True)
    vmodel = None if dry else get_model(vision=True)

    items, tok_in, tok_out, skipped = [], 0, 0, 0
    for pi, f in enumerate(files, 1):
        regions = RR.detect(f)
        if not regions:
            skipped += 1
            print(f"[{pi}/{len(files)}] {f.name[-20:]}  无红笔标记 → 跳过（0 token）")
            continue
        print(f"[{pi}/{len(files)}] {f.name[-20:]}  {len(regions)} 个红框区域")
        for k, r in enumerate(regions, 1):
            crop = fig_dir / f"{f.stem}_r{k}.jpg"
            RR.crop(f, r, crop)
            item = {
                "question_number": None,
                "question_text": "",
                "wrong_answer": "",
                "needs_figure": False,
                "_source_image": f.name,
                "_region": k,
                "_crop_image": f"插图/{crop.name}",
                "_box": {kk: round(vv, 4) for kk, vv in r.items() if kk != "red"},
                "_size": _img_tokens_note(crop),
            }
            if dry:
                items.append(item)
                print(f"    · 区域{k} 已裁 {item['_size']} → {crop.name}")
                continue
            b64 = base64.b64encode(crop.read_bytes()).decode()
            try:
                resp = _call_vision(client, vmodel, b64)
                u = getattr(resp, "usage", None)
                if u:
                    tok_in += getattr(u, "prompt_tokens", 0) or 0
                    tok_out += getattr(u, "completion_tokens", 0) or 0
                raw = getattr(resp.choices[0].message, "content", "") or ""
            except (OSError, ValueError, RuntimeError) as e:
                print(f"    · 区域{k} ❌ {type(e).__name__}: {str(e)[:60]}")
                item["question_text"] = f"（识别失败：{type(e).__name__}）"
                items.append(item)
                continue
            arr = _json_from(raw)
            if not arr:
                print(f"    · 区域{k} ⚠️ 没解析出 JSON：{raw[:60]}")
                item["question_text"] = raw.strip()[:500]
                items.append(item)
                continue
            # 一个红框里可能有好几小题
            for j, q in enumerate(arr):
                it = dict(item)
                if j:
                    it["_crop_image"] = item["_crop_image"]      # 同框多题共用一张图
                    it["_region"] = f"{k}.{j + 1}"
                it["question_number"] = str(q.get("q") or "")
                it["question_text"] = PL._repair_latex_escapes(str(q.get("t") or ""))
                it["wrong_answer"] = PL._repair_latex_escapes(str(q.get("a") or "").strip())
                it["needs_figure"] = bool(q.get("f"))
                PL.normalize_question(it, text_fields=("question_text", "wrong_answer"))
                items.append(it)
            txt = (items[-1].get("question_text") or "").replace("\n", " ")[:46]
            print(f"    · 区域{k} → {len(arr)} 题｜{txt}…")

    print(f"\n🧾 token 消耗：输入 {tok_in} + 输出 {tok_out} = {tok_in + tok_out}"
          f"（{len(files) - skipped} 页调用，{skipped} 页无红笔跳过）")

    items = PL.dedupe_mistakes(items)
    print(f"🔢 去重后 {len(items)} 题")

    if dry:
        print("[--dry] 只裁图，未调用模型，不生成文档")
        (BASE / f"_lite_dry_{date_str}.json").write_text(
            json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        return items

    # ---- 出文档：题号与题干同行（用户偏好），图紧跟其后 ----
    write_doc(date_str, items, doc_dir, {"in": tok_in, "out": tok_out})
    return items


def retry_empty(date_str: str, min_len: int = 10):
    """定点补识：题干为空/过短的题，把框放大后重新识别（只花这几题的 token）"""
    import base64
    doc = MISTAKE_DIR / date_str / "文档"
    js = sorted(doc.glob("错题图文_*.json"))
    if not js:
        print("❌ 没找到 错题图文_*.json")
        return
    data = json.loads(js[-1].read_text(encoding="utf-8"))
    qs = data["questions"]
    bad = [i for i, q in enumerate(qs)
           if len((q.get("question_text") or "").strip()) < min_len]
    if not bad:
        print("✅ 没有空题干/过短的题，不需要补识")
        return
    print(f"🔧 待补识 {len(bad)} 题：{[i + 1 for i in bad]}")
    client = make_client(vision=True)
    vmodel = get_model(vision=True)
    ti = to = 0
    for i in bad:
        q = qs[i]
        src = MISTAKE_DIR / date_str / q["_source_image"]
        if not src.exists():
            print(f"[{i + 1}] ❌ 找不到源图 {q['_source_image']}")
            continue
        b = dict(q.get("_box") or {})
        # 红笔通常画在答案行/图形上，题干在上方 → 向上多扩（12%）、向下少扩（5%）
        big = {"x1": max(0.0, b.get("x1", 0) - 0.05), "y1": max(0.0, b.get("y1", 0) - 0.12),
               "x2": min(1.0, b.get("x2", 1) + 0.05), "y2": min(1.0, b.get("y2", 1) + 0.05)}
        crop = doc / "插图" / f"{src.stem}_r{str(q.get('_region')).split('.')[0]}_big.jpg"
        RR.crop(src, big, crop)
        b64 = base64.b64encode(crop.read_bytes()).decode()
        try:
            resp = _call_vision(client, vmodel, b64)
            u = getattr(resp, "usage", None)
            if u:
                ti += getattr(u, "prompt_tokens", 0) or 0
                to += getattr(u, "completion_tokens", 0) or 0
            arr = _json_from(getattr(resp.choices[0].message, "content", "") or "")
        except (OSError, ValueError, RuntimeError) as e:
            print(f"[{i + 1}] ❌ {type(e).__name__}: {str(e)[:60]}")
            continue
        if not arr:
            print(f"[{i + 1}] ⚠️ 还是没识别出内容（该区域可能只是红笔批改符号，不是题目）")
            q["_note"] = "红笔标记区无题干，待人工确认"
            continue
        o = arr[0]
        q["question_text"] = PL.normalize_latex(
            PL._repair_latex_escapes(str(o.get("t") or "")))
        q["wrong_answer"] = str(o.get("a") or "").strip()
        q["needs_figure"] = bool(o.get("f"))
        if o.get("q"):
            q["question_number"] = PL.clean_qnum(str(o["q"]))
        q["_crop_image"] = f"插图/{crop.name}"
        q["_box"] = {k: round(v, 4) for k, v in big.items()}
        print(f"[{i + 1}] ✅ {(q['question_text'] or '')[:56]}…")
    js[-1].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    data.setdefault("tokens", {})
    data["tokens"]["retry_in"] = data["tokens"].get("retry_in", 0) + ti
    data["tokens"]["retry_out"] = data["tokens"].get("retry_out", 0) + to
    js[-1].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n🧾 补识 token：输入 {ti} + 输出 {to} = {ti + to}")


def build_docs(date_str: str):
    """用已有的 错题图文_*.json 重出 md/docx（不调模型，0 token）"""
    doc = MISTAKE_DIR / date_str / "文档"
    js = sorted(doc.glob("错题图文_*.json"))
    if not js:
        print("❌ 没找到 错题图文_*.json")
        return
    data = json.loads(js[-1].read_text(encoding="utf-8"))
    write_doc(date_str, data["questions"], doc, data.get("tokens") or {})


def write_doc(date_str: str, items: list, doc_dir: Path, tokens: dict) -> Path:
    """题号与题干同行，图紧跟其后（用户偏好）"""
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    lines = ["# 错题图文（整理）", "", f"生成时间: {datetime.now():%Y-%m-%d %H:%M}", "",
             f"共 {len(items)} 道题", "", "---", ""]
    last_img = None
    for i, q in enumerate(items, 1):
        src_img = q.get("_source_image") or "—"
        if src_img != last_img:
            lines += [f"**📷 来源图片：{src_img}**", ""]
            last_img = src_img
        txt = (q.get("question_text") or "").strip()
        qn = q.get("question_number") or "未标注"
        head = f"**{i}、**" if qn in ("未标注", "", None) else f"**{i}（{qn}）、**"
        lines += [head + txt, ""]
        if q.get("_crop_image"):
            lines += [f"![]({q['_crop_image']})", ""]
        wa = (q.get("wrong_answer") or "").strip()
        lines += [f"**我的答案：**{wa or '（空白/不会做）'}", ""]
        if q.get("correct_answer"):
            lines += [f"**正确答案：**{q['correct_answer']}", ""]
            for k, s in enumerate(q.get("steps") or [], 1):
                lines += [f"{k}. {s}"]
            if q.get("analysis"):
                lines += [f"**错因：**{q['analysis']}"]
            lines += [""]
        lines += ["　"] * 5 + [""]
    md = doc_dir / f"错题图文_{ts}.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    docx = doc_dir / f"错题图文_{ts}.docx"
    PL.md2docx(md, docx)
    (doc_dir / f"错题图文_{ts}.json").write_text(
        json.dumps({"date": date_str, "tokens": tokens, "questions": items},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✅ {docx.name if docx.exists() else md.name}（{len(items)} 题）")
    return docx


def solve(date_str: str, picks: str):
    """按需给指定题补答案解析（只调这几题，token 极省）"""
    doc = MISTAKE_DIR / date_str / "文档"
    js = sorted(doc.glob("错题图文_*.json"))
    if not js:
        print("❌ 先跑一次 pipeline_lite.py 生成 错题图文_*.json")
        return
    data = json.loads(js[-1].read_text(encoding="utf-8"))
    qs = data["questions"]
    want = set()
    for part in picks.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            want |= set(range(int(a), int(b) + 1))
        elif part:
            want.add(int(part))
    client = make_client(vision=False)
    tmodel = get_model(vision=False)
    ti = to = 0
    for i in sorted(want):
        if not (1 <= i <= len(qs)):
            print(f"⚠️ 第{i}题不存在（共{len(qs)}题）")
            continue
        q = qs[i - 1]
        prompt = PROMPT_SOLVE % ((q.get("question_text") or "")[:900],
                                 q.get("wrong_answer") or "（空白）")
        try:
            r = client.chat.completions.create(
                model=tmodel, max_tokens=2500, temperature=0.2, timeout=240,
                messages=[{"role": "user", "content": prompt}],
                extra_body={"thinking": {"type": "disabled"}})
            u = getattr(r, "usage", None)
            if u:
                ti += getattr(u, "prompt_tokens", 0) or 0
                to += getattr(u, "completion_tokens", 0) or 0
            raw = getattr(r.choices[0].message, "content", "") or ""
            obj = _json_from(raw)
            if not obj:
                print(f"[{i}] ⚠️ 没解析出 JSON：{raw[:50]}")
                continue
            o = obj[0] if isinstance(obj, list) else obj
            q["correct_answer"] = o.get("ans", "")
            q["steps"] = o.get("steps") or []
            q["analysis"] = o.get("why", "")
            q["takeaway"] = o.get("key", "")
            print(f"[{i}] ✅ {str(q['correct_answer'])[:50]}")
        except (OSError, ValueError, RuntimeError) as e:
            print(f"[{i}] ❌ {type(e).__name__}: {str(e)[:60]}")
    js[-1].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n🧾 本次补解析 token：输入 {ti} + 输出 {to} = {ti + to}")
    print(f"   已写回 {js[-1].name}（重跑 --from-json 可出含解析的文档）")


def main():
    ap = argparse.ArgumentParser(description="低 token 错题图文整理")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--dry", action="store_true", help="只本地裁图，不调模型（0 token）")
    ap.add_argument("--max-pages", type=int, default=0)
    ap.add_argument("--src", default="", help="图片目录（默认 02_错题文件/<日期>）")
    ap.add_argument("--solve", default="", help="按需补答案解析，如 3,7,12-15")
    ap.add_argument("--retry-empty", action="store_true",
                    help="只把空题干/过短的题放大框重识（极省 token）")
    ap.add_argument("--build-docs", action="store_true",
                    help="用已有 JSON 重出文档（0 token）")
    args = ap.parse_args()

    if args.solve:
        solve(args.date, args.solve)
        return
    if args.retry_empty:
        retry_empty(args.date)
        build_docs(args.date)
        return
    if args.build_docs:
        build_docs(args.date)
        return
    run(args.date, dry=args.dry, max_pages=args.max_pages,
        src_dir=Path(args.src) if args.src else None)


if __name__ == "__main__":
    main()
