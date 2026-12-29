# -*- coding: utf-8 -*-
"""
🧹 figure_text_dedup — 删掉题干里「与配图重复」的文字
==========================================================
配图（表格/数轴/几何图）已经单独插到题目里了，题干再用文字把表格各行各列、
图上的数字标注复述一遍就重复了。本脚本让视觉模型对照配图，只删掉重复那一段，
其余文字一个字不动。

用法:
  python scripts/figure_text_dedup.py --date 2026-12-28            # 预览（不改文件）
  python scripts/figure_text_dedup.py --date 2026-12-28 --apply    # 写回 json 并重建文档
"""

import argparse
import base64
import json
import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

PROMPT_DEDUP = r"""下面是一道题的题干（来自图片识别，可能把配图里的内容也用文字抄了一遍）。
配图已经单独插到题目里了，所以题干里**成段复述配图内容**的文字要删掉。

【什么时候才删】—— 只有题干里出现**成段/表格化的复述**时才删，例如：
  · 把一张表格的行、列、每个单元格内容写成文字（如「数量｜不超过30瓶｜30瓶以上… 价格｜3元｜2.6元…」）
  · 把图上的多个数据点/标注成串列出来

【什么时候不要动】—— 以下情况**原样返回题干**：
  · 只是「如图」「见下图」这种引用
  · 只是个别条件句（如「CD 在 AB 右侧」「点 M 表示 −6」这种只有一两个信息）
  · 题干里本来就该有的数字、单位、小问（1）（2）

【硬性要求】
1. **只能删，不能改**：除了删除重复内容（和插入「（见下图）」/「（见下表）」），
   其余部分必须一字不差原样保留 —— 包括 $...$ 的 LaTeX、空格、下划线、标点、题号、数字。
   绝对不要重排、不要改写、不要把 ____ 改成 under­line 命令、不要去掉 $。
2. 输出必须明显短于原文（删掉的应是整段）。
3. 只输出修改后的题干文本本身：不要解释、不要引号、不要代码块、不要「题干：」前缀。

【原题干】
"""


def _squash(s: str) -> str:
    """去掉空白和「（见下图）/（见下表）」这类插入语，用于比较「是不是只删不改」"""
    t = re.sub(r"[（(][ \t]*见下[图表][ \t]*[）)]|见下[图表]", "", str(s or ""))
    return re.sub(r"\s+", "", t)


def _is_deletion_only(old: str, new: str) -> bool:
    """新文本是不是「旧文本删掉一些字符」得到的（允许插入见下图/见下表）"""
    o, n = _squash(old), _squash(new)
    it = iter(o)
    return all(ch in it for ch in n)


def _docs(date: str) -> Path:
    return BASE / "02_错题文件" / date / "文档"


def _latest_json(date: str):
    d = _docs(date)
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    return (files[-1] if files else None)


def dedup_text(client, model, text: str, fig: Path) -> str:
    b64 = base64.b64encode(fig.read_bytes()).decode()
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT_DEDUP + text},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]}],
        max_tokens=4000,
        temperature=0.1,
    )
    out = (resp.choices[0].message.content or "").strip()
    out = re.sub(r"^```[a-z]*\s*|\s*```$", "", out, flags=re.I).strip()
    out = re.sub(r"^(修改后的题干|题干)[:：]\s*", "", out).strip()
    return out


def run(date: str, apply: bool = False, rebuild: bool = True) -> dict:
    jp = _latest_json(date)
    if not jp:
        return {"date": date, "error": "没有 错题数据_*.json"}
    d = _docs(date)
    data = json.loads(jp.read_text(encoding="utf-8"))
    qs = data.get("questions") or []
    from llm_provider import make_client, get_model
    client = make_client()
    model = get_model(vision=True)
    changed = 0
    for i, q in enumerate(qs, 1):
        rel = q.get("_diagram_image") or (None if q.get("_shot_image") else q.get("_crop_image"))
        if not rel:
            continue
        fig = d / rel
        if not fig.exists():
            continue
        old = q.get("question_text") or ""
        if not old.strip():
            continue
        try:
            new = dedup_text(client, model, old, fig)
        except Exception as e:
            print(f"  ✗ 题{i}: {type(e).__name__}: {str(e)[:100]}")
            continue
        if not new or len(new) >= len(old) - 2:
            print(f"  · 题{i}: 没有重复，保持原样")
            continue
        if (len(old) - len(new)) / max(1, len(old)) < 0.15:
            print(f"  · 题{i}: 删得很少（{len(old)}→{len(new)}），不算成段重复，跳过")
            continue
        if not _is_deletion_only(old, new):
            print(f"  · 题{i}: 模型改写了内容（不是纯删除），拒绝使用")
            continue
        if (len(old) - len(new)) / max(1, len(old)) < 0.15:
            print(f"  · 题{i}: 删得很少（{len(old)}→{len(new)}），不算成段重复，跳过")
            continue
        if not _is_deletion_only(old, new):
            print(f"  · 题{i}: 模型改写了内容（不是纯删除），拒绝使用")
            continue
        print(f"  ✓ 题{i}: {len(old)} → {len(new)} 字")
        if apply:
            q["question_text"] = new
            q["_text_dedup"] = "1"
            changed += 1
        else:
            print("     新题干:", new[:120].replace("\n", " "))
    if apply and changed:
        jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if rebuild:
            import pipeline as PL
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            PL.write_mistake_docs(qs, d, ts)
    return {"date": date, "changed": changed, "json": jp.name}


def main():
    ap = argparse.ArgumentParser(description="删掉题干里与配图重复的文字")
    ap.add_argument("--date", required=True)
    ap.add_argument("--apply", action="store_true", help="写回 json 并重建文档")
    ap.add_argument("--no-rebuild", action="store_true")
    args = ap.parse_args()
    r = run(args.date, apply=args.apply, rebuild=not args.no_rebuild)
    print(("✅ " if not r.get("error") else "❌ ") + json.dumps(r, ensure_ascii=False))
    return 0 if not r.get("error") else 1


if __name__ == "__main__":
    sys.exit(main() or 0)
