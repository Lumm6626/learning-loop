# -*- coding: utf-8 -*-
"""
📚 知识笔记生成 — 从上传的试卷自动整理知识点
==========================================================
把 01_原始素材/<日期>/ 里的试卷页图喂给 AI 视觉模型，
提取「小学/初中」对应学段的知识点、方法公式、易错点、例题，
聚合成 Obsidian 可用的知识笔记 + 复习提纲。

输出：
  笔记/知识笔记/<科目>_<章节>.md          Obsidian 知识笔记（带 tags）
  02_错题文件/<日期>/文档/知识提纲_<日期>.md   汇总复习提纲
  02_错题文件/<日期>/文档/知识提纲_<日期>.docx  Word 版（有 pandoc 时）

用法:
  python scripts/knowledge_notes.py --date 2026-08-02
  python scripts/knowledge_notes.py --date 2026-08-02 --max-pages 3   # 只跑前3页试水
  python scripts/knowledge_notes.py                    # 默认今天
"""

import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import re
import json
import argparse
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
RAW_DIR = BASE / "01_原始素材"
MISTAKE_DIR = BASE / "02_错题文件"
NOTES_DIR = BASE / "笔记" / "知识笔记"
def _find_pandoc() -> str:
    import shutil as _sh
    hit = _sh.which("pandoc")
    if hit:
        return hit
    home = Path.home()
    for c in (home / "AppData/Local/Pandoc/pandoc.exe",
              r"C:/Program Files/Pandoc/pandoc.exe"):
        if Path(c).exists():
            return str(c)
    try:
        for p in (home / "AppData/Local/Microsoft/WinGet/Packages").glob("*Pandoc*/pandoc-*/pandoc.exe"):
            return str(p)
    except OSError:
        pass
    return "pandoc"


PANDOC = _find_pandoc()
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

PROMPT = """你是一位经验丰富的数学教研员。请仔细阅读这张试卷页，提取其中的知识点。

要求：
1. 判断学段：小学 / 初中
2. 判断章节/专题（从页面标题读取，如「专题01 数的认识」）
3. 逐个提炼知识点，每个知识点包含：核心概念、方法/公式、易错点、示例

严格返回 JSON（不要输出其他文字）：
{
  "stage": "小学",
  "chapter": "专题01 数的认识",
  "knowledge_points": [
    {
      "name": "大数的读写",
      "core": "分级读数，四位一级，从高位读起",
      "methods": ["先分级：从右往左四位一级", "每级按个级读法读，末尾加级别名称"],
      "pitfalls": ["中间连续的0只读一个零", "末尾的0不读"],
      "examples": ["读出 48032015 → 四千八百零三万二千零一十五"]
    }
  ]
}
只输出 JSON，不要 markdown 代码块。"""


def banner(t):
    print()
    print("=" * 58)
    print(f"  {t}")
    print("=" * 58)


def extract_json(text: str) -> dict:
    if not text:
        return {}
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    raw = m.group(1) if m else None
    if not raw:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e > s:
            raw = text[s:e + 1]
    if not raw:
        return {}
    for attempt in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    return {}


def find_pages(date: str, max_pages: int = 0):
    """找某天的试卷页图（优先原始素材整页，其次错题截图）"""
    for folder, label in ((RAW_DIR / date, "试卷整页"),
                          (MISTAKE_DIR / date / "截图", "错题截图")):
        if folder.is_dir():
            imgs = sorted([f for f in folder.iterdir()
                           if f.is_file() and f.suffix.lower() in IMAGE_EXTS])
            if imgs:
                if max_pages:
                    imgs = imgs[:max_pages]
                return imgs, label
    return [], ""


def analyze_page(client, model, img: Path) -> dict:
    """分析单页，返回 {stage, chapter, knowledge_points}"""
    import base64
    from PIL import Image

    im = Image.open(img)
    im.thumbnail((1600, 1600))
    tmp = BASE / "_kn_tmp.jpg"
    im.save(tmp, "JPEG", quality=88)
    b64 = base64.b64encode(tmp.read_bytes()).decode()
    tmp.unlink(missing_ok=True)

    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url",
             "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}],
        max_tokens=24000,
        temperature=0.2,
    )
    content = resp.choices[0].message.content or ""
    # reasoning 模型看图费 token，空回复则加大重试
    if not content.strip():
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}],
            max_tokens=32000,
            temperature=0.2,
        )
        content = resp.choices[0].message.content or ""
    data = extract_json(content)
    if not data.get("knowledge_points"):
        # JSON 可能被截断，抢救完整对象
        salvaged = []
        depth, start, in_str, esc = 0, -1, False, False
        for i, ch in enumerate(content):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                if depth:
                    depth -= 1
                    if depth == 0 and start != -1:
                        try:
                            o = json.loads(content[start:i + 1])
                            if isinstance(o, dict) and "name" in o:
                                salvaged.append(o)
                        except json.JSONDecodeError:
                            pass
                        start = -1
        if salvaged:
            data = {"stage": data.get("stage", ""),
                    "chapter": data.get("chapter", ""),
                    "knowledge_points": salvaged}
    return data


def normalize_chapter(s: str) -> str:
    """归一化章节名：去掉「第五讲 / 第3章 / 专题01」等前缀，便于合并"""
    s = (s or "").strip()
    s = re.sub(r'^第[一二三四五六七八九十百零\d]+[讲章节单元课时]\s*', '', s)
    s = re.sub(r'^专题\s*\d+\s*[_\s]*', '', s)
    return s.strip(' :：·-—_') or s


def merge_pages(results, fallback_topic: str):
    """按主题聚合知识点：优先用文件名主题（一页一个主题），同名知识点合并"""
    chapters = OrderedDict()
    for r in results:
        ai_chapter = normalize_chapter(r.get("chapter") or "")
        # 文件名主题优先（已人工/工具规范过）；没有才用 AI 章节名
        chapter = (fallback_topic or "").strip() or ai_chapter or "未分类"
        stage = (r.get("stage") or "").strip()
        c = chapters.setdefault(chapter, {"stage": stage, "points": OrderedDict(),
                                          "ai_chapters": []})
        if stage and not c["stage"]:
            c["stage"] = stage
        if ai_chapter and ai_chapter not in c["ai_chapters"] and ai_chapter != chapter:
            c["ai_chapters"].append(ai_chapter)
        for kp in r.get("knowledge_points") or []:
            name = (kp.get("name") or "").strip()
            if not name:
                continue
            slot = c["points"].setdefault(
                name, {"core": "", "methods": [], "pitfalls": [], "examples": []})
            if not slot["core"] and kp.get("core"):
                slot["core"] = kp["core"]
            for key in ("methods", "pitfalls", "examples"):
                for v in kp.get(key) or []:
                    v = str(v).strip()
                    if v and v not in slot[key]:
                        slot[key].append(v)
    return chapters


def write_note(subject: str, chapter: str, info: dict, date: str,
               page_count: int, out_path: Path) -> None:
    stage = info["stage"] or "未判定"
    lines = [
        "---",
        f"tags: [知识笔记, {subject}, {stage}]",
        f"date: {date}",
        f"stage: {stage}",
        f"pages: {page_count}",
        f"updated: {datetime.now().strftime('%Y-%m-%d')}",
        "---",
        "",
        f"# {subject} · {chapter}",
        "",
        f"> 来源：{date} 试卷 {page_count} 页 ｜ 学段：**{stage}** ｜ "
        f"生成：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        f"共 **{len(info['points'])}** 个知识点",
        "",
        "## 📌 知识框架",
        "",
    ]
    for i, name in enumerate(info["points"], 1):
        lines.append(f"{i}. {name}")
    lines.append("")

    for i, (name, d) in enumerate(info["points"].items(), 1):
        lines.append(f"## {i}. {name}")
        lines.append("")
        if d["core"]:
            lines.append(f"**核心**：{d['core']}")
            lines.append("")
        if d["methods"]:
            lines.append("**方法 / 公式**")
            lines.append("")
            for m in d["methods"]:
                lines.append(f"- {m}")
            lines.append("")
        if d["pitfalls"]:
            lines.append("**易错点**")
            lines.append("")
            for p in d["pitfalls"]:
                lines.append(f"- ⚠️ {p}")
            lines.append("")
        if d["examples"]:
            lines.append("**例题**")
            lines.append("")
            for e in d["examples"]:
                lines.append(f"- {e}")
            lines.append("")
        lines.append("---")
        lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="从试卷生成知识笔记")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--subject", default="", help="科目，默认从文件名推断")
    ap.add_argument("--max-pages", type=int, default=0, help="只处理前 N 页（试水用）")
    args = ap.parse_args()

    banner("📚 知识笔记生成：从试卷整理知识点")
    print(f"  日期: {args.date}")

    sys.path.insert(0, str(BASE / "scripts"))
    from llm_provider import make_client, get_model, describe
    print(f"  模型: {describe()}")

    pages, label = find_pages(args.date, args.max_pages)
    if not pages:
        print(f"\n  ❌ {args.date} 没有找到试卷图片")
        print("     先把试卷传到 01_原始素材/<日期>/")
        return
    print(f"  来源: {label} ｜ 共 {len(pages)} 页")
    for p in pages[:4]:
        print(f"    · {p.name}")
    if len(pages) > 4:
        print(f"    … 共 {len(pages)} 页")

    try:
        client = make_client()
        model = get_model(vision=True)
    except Exception as e:
        print(f"\n  ❌ AI 初始化失败: {e}")
        return

    results = []
    print()
    for i, img in enumerate(pages, 1):
        print(f"  [{i}/{len(pages)}] 分析 {img.name[:40]} ...", end="", flush=True)
        try:
            r = analyze_page(client, model, img)
            kps = r.get("knowledge_points") or []
            print(f" {len(kps)} 个知识点" + (f"（{r.get('chapter','')}）" if r.get("chapter") else ""))
            results.append(r)
        except Exception as e:
            print(f" 失败: {type(e).__name__}: {str(e)[:70]}")

    if not results:
        print("\n  ❌ 没有成功分析任何页面")
        return

    # 科目：参数优先，否则从文件名推断
    subject = args.subject
    if not subject:
        for img in pages:
            m = re.match(r"\d{4}-\d{2}-\d{2}_([^_]+?)_", img.stem)
            if m:
                subject = m.group(1)
                break
    subject = subject or "数学"

    # 章节兜底名
    fallback = ""
    for img in pages:
        m = re.match(r"\d{4}-\d{2}-\d{2}_[^_]+?_(.+?)_第\d+页", img.stem)
        if m:
            fallback = m.group(1)
            break

    chapters = merge_pages(results, fallback)
    print(f"\n  聚合结果：{len(chapters)} 个章节 / "
          f"{sum(len(c['points']) for c in chapters.values())} 个知识点")

    # 写 Obsidian 知识笔记（每章节一个文件）
    written = []
    for chapter, info in chapters.items():
        safe_ch = re.sub(r'[\\/:*?"<>|]', "_", chapter)
        path = NOTES_DIR / f"{subject}_{safe_ch}.md"
        write_note(subject, chapter, info, args.date, len(pages), path)
        written.append(path)
        print(f"    ✅ {path.relative_to(BASE)}")

    # 写汇总提纲
    doc_dir = MISTAKE_DIR / args.date / "文档"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    outline = [
        f"# 知识提纲 · {subject}",
        "",
        f"日期: {args.date} ｜ 页数: {len(pages)} ｜ 生成: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "---",
        "",
    ]
    for chapter, info in chapters.items():
        outline.append(f"## {chapter}" + (f"（{info['stage']}）" if info["stage"] else ""))
        outline.append("")
        for name, d in info["points"].items():
            outline.append(f"### {name}")
            if d["core"]:
                outline.append(f"- **核心**：{d['core']}")
            for m in d["methods"]:
                outline.append(f"- 方法：{m}")
            for p in d["pitfalls"]:
                outline.append(f"- ⚠️ 易错：{p}")
            outline.append("")
        outline.append("---")
        outline.append("")

    outline_path = doc_dir / f"知识提纲_{ts}.md"
    outline_path.write_text("\n".join(outline), encoding="utf-8")
    print(f"    ✅ {outline_path.relative_to(BASE)}")

    # 转 Word
    if Path(PANDOC).exists():
        import subprocess
        docx = doc_dir / f"知识提纲_{ts}.docx"
        r = subprocess.run(
            [PANDOC, str(outline_path), "-o", str(docx),
             "--from", "markdown", "--to", "docx"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            print(f"    ✅ {docx.relative_to(BASE)}")

    print()
    print("=" * 58)
    print("  ✅ 知识笔记生成完成")
    print("=" * 58)
    print(f"  Obsidian 笔记: {NOTES_DIR.relative_to(BASE)}/")
    print(f"  复习提纲    : {outline_path.relative_to(BASE)}")
    print()
    print("  建议：在 Obsidian 里打开 learning-loop 作为仓库，用图谱视图看知识点关联")
    print("=" * 58)


if __name__ == "__main__":
    main()
