# -*- coding: utf-8 -*-
"""
🖼️ run_images.py — 对「任意图片文件夹」跑错题识别流水线
==========================================================
pipeline.py 的 find_images 只认两个约定目录：
  02_错题文件/<日期>/截图/   和   01_原始素材/<日期>/

但实际经常遇到：红框错题图直接扔在 02_错题文件/<日期>/ 根下（不在 截图/ 里），
或者某一批图不想动 01_原始素材（避免把没圈错的原始扫描页也识别一遍）。

这个脚本复用 pipeline 的全部识别/文档/出题函数，只把「图片来源」换成指定文件夹。

用法:
  python scripts/run_images.py --dir "02_错题文件/2026-12-04" --date 2026-12-04
  python scripts/run_images.py --dir <图目录> --date <日期> --count 6      # 出 6 道练习
  python scripts/run_images.py --dir <图目录> --date <日期> --dry-run      # 只识别不出文档
  python scripts/run_images.py --dir <图目录> --date <日期> --max-images 3 # 先试 3 张
"""

import sys
import argparse
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import pipeline as P  # noqa: E402


def collect_images(img_dir: Path, max_images: int = 0) -> list:
    """收集目录下的图片（不递归，按文件名排序）"""
    imgs = [f for f in sorted(img_dir.iterdir())
            if f.is_file() and f.suffix.lower() in P.IMAGE_EXTS]
    if max_images:
        imgs = imgs[:max_images]
    return imgs


def main():
    ap = argparse.ArgumentParser(description="对任意图片文件夹跑错题识别")
    ap.add_argument("--dir", required=True, help="图片文件夹（相对 learning-loop 或绝对路径）")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                    help="归属日期，决定输出目录（默认今天）")
    ap.add_argument("--count", type=int, default=5, help="练习题数量（默认 5）")
    ap.add_argument("--max-images", type=int, default=0, help="只识别前 N 张图（试水用）")
    ap.add_argument("--dry-run", action="store_true", help="只识别，不生成文档")
    args = ap.parse_args()

    img_dir = Path(args.dir)
    if not img_dir.is_absolute():
        img_dir = BASE / img_dir
    if not img_dir.is_dir():
        print(f"  ❌ 目录不存在: {img_dir}")
        return 1

    P.banner("🔁 错题识别（自定义图源）：识别 → 整理 → 出题")
    print(f"  日期: {args.date}")
    print(f"  图源: {img_dir}")

    from llm_provider import make_client, get_model, describe
    print(f"  模型: {describe()}")

    try:
        client = make_client()
        vision_model = get_model(vision=True)
        text_model = get_model(vision=False)
    except Exception as e:  # noqa: BLE001
        print(f"\n  ❌ AI 初始化失败: {e}")
        return 1

    # ---- 1. 找图 ----
    P.step(1, 4, "找待识别的图片")
    images = collect_images(img_dir, args.max_images)
    if not images:
        print(f"    ❌ {img_dir} 里没有图片（支持 {sorted(P.IMAGE_EXTS)}）")
        return 1
    print(f"    来源: 自定义文件夹  |  共 {len(images)} 张")
    for f in images[:5]:
        print(f"      · {f.name}")
    if len(images) > 5:
        print(f"      … 等 {len(images)} 张")

    # ---- 2. 识别 ----
    P.step(2, 4, "AI 识别错题（红框驱动）")
    crop_dir = P.MISTAKE_DIR / args.date / "文档" / "插图"
    mistakes = P.analyze_images(images, "红框错题图", client, vision_model, crop_dir)
    if not mistakes:
        print("\n    ❌ 没识别到错题（可能图片没有红色标记，或图片不清晰）")
        return 1
    print(f"\n    ✅ 识别到 {len(mistakes)} 道错题：")
    for i, q in enumerate(mistakes, 1):
        txt = (q.get("question_text") or "").replace("\n", " ")[:60]
        print(f"      [{i}] 题{q.get('question_number','?')} | {txt}…"
              f"  →  {q.get('correct_answer','')}")

    if args.dry_run:
        print("\n  [预览模式] 不生成文档")
        return 0

    # ---- 3. 并入已有错题 + 人工更正 + 文档 ----
    try:
        mistakes = P.merge_with_existing(args.date, mistakes)
    except Exception as e:  # noqa: BLE001
        print(f"\n  ❌ 合并已有错题失败（已中止，未改动任何文件）: {e}")
        return 1
    mistakes = P.apply_corrections(mistakes, args.date)
    P.step(3, 4, "生成错题文档")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_mistake = P.MISTAKE_DIR / args.date / "文档"
    m = P.write_mistake_docs(mistakes, out_mistake, ts)
    set_doc = m['set_docx'] if m['set_docx'].exists() else m['set_md']
    data_doc = m['data_docx'] if m['data_docx'].exists() else m['data_md']
    print(f"    错题集（重做练习）: {set_doc.name}")
    print(f"    错题数据（含解析）: {data_doc.name}")
    print(f"    结构化 JSON     : {m['json'].name}")

    # ---- 4. 出练习题 ----
    P.step(4, 4, "基于错题出针对性练习题")
    questions = P.generate_practice(mistakes, args.count, client, text_model)
    out_practice = P.PRACTICE_DIR / args.date
    if not questions:
        print("    ⚠️ 出题失败，跳过")
    else:
        p = P.write_practice_docs(questions, out_practice, ts)
        prac_doc = p['practice_docx'] if p['practice_docx'].exists() else p['practice_md']
        ans_doc = p['answer_docx'] if p['answer_docx'].exists() else p['answer_md']
        print(f"    练习题          : {prac_doc.name}")
        print(f"    答案与解析      : {ans_doc.name}")
        print()
        for i, q in enumerate(questions, 1):
            print(f"      [{i}] {q.get('target','')} → 答案 {q.get('answer','')}")

    print()
    print("=" * 60)
    print("  ✅ 全部完成")
    print("=" * 60)
    print(f"  错题文档: {out_mistake}")
    if questions:
        print(f"  练习题  : {out_practice}")
    print()
    print("  下一步建议:")
    print("    1. 打开「错题集.docx」打印出来，重做一遍")
    print("    2. 打开「练习题.docx」做针对性练习")
    print("    3. 做完对照「答案与解析.docx」批改")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
