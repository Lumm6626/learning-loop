# -*- coding: utf-8 -*-
"""
原始素材 & 错题文件 自动重命名 Bot
======================================
启动即扫描，Bot 自动检测科目/知识点/页码，
一次性展示结果，确认后立即执行。

用法:
  python scripts/auto_rename.py              # 扫描+确认+执行
  python scripts/auto_rename.py --dry-run    # 只看不执行
  python scripts/auto_rename.py --yes        # 全自动执行
"""

import os, sys, re, json, subprocess, argparse
from pathlib import Path
from typing import List, Tuple, Dict

# ===== 配置 =====
BASE = Path(__file__).resolve().parent.parent
TESSERACT_EXE = r"C:/Program Files/Tesseract-OCR/tesseract.exe"
TESSDATA_DIR = os.environ.get("TESSDATA_PREFIX", str(BASE / "tessdata"))
os.environ.setdefault('TESSDATA_PREFIX', TESSDATA_DIR)

RAW_DIR = BASE / "01_原始素材"
MISTAKE_DIR = BASE / "02_错题文件"

# ===== Bot 猜测用关键词 =====
SUBJECT_KW: Dict[str, List[str]] = {
    "数学": ["方程", "函数", "几何", "三角", "代数", "数列", "概率", "统计",
             "图形", "面积", "体积", "坐标", "一元一次", "二元一次", "不等式",
             "勾股", "圆周", "平方", "立方", "测量", "专题", "长方体", "正方体"],
    "语文": ["阅读", "作文", "文言文", "古诗", "诗词", "默写", "拼音", "汉字", "成语", "修辞"],
    "英语": ["grammar", "reading", "vocabulary", "完形", "听力"],
    "物理": ["力学", "电学", "光学", "热学", "磁场", "电场", "速度", "牛顿", "欧姆", "浮力", "压强"],
    "化学": ["反应", "元素", "化学式", "方程式", "酸碱", "氧化", "还原", "溶液"],
}

TOPIC_KW: Dict[str, Dict[str, List[str]]] = {
    "数学": {
        "一元一次方程": ["一元一次方程", "移项", "去分母", "去括号", "合并同类项"],
        "二元一次方程组": ["二元一次", "方程组", "代入", "消元"],
        "不等式": ["不等式", "不等式组", "解集"],
        "平面几何": ["三角形", "四边形", "平行", "相似", "全等", "图形", "面积", "周长"],
        "立体几何": ["长方体", "正方体", "圆柱", "圆锥", "体积", "表面积"],
        "图形的测量": ["图形的测量", "测量", "面积", "体积", "周长", "表面积"],
        "函数": ["一次函数", "二次函数", "反比例", "坐标系", "图像"],
        "统计与概率": ["统计", "概率", "平均数", "中位数", "方差"],
    },
}


def safe_print(text: str = "", end: str = "\n"):
    try:
        print(text, end=end)
    except UnicodeEncodeError:
        try:
            print(text.encode('gbk', errors='replace').decode('gbk'), end=end)
        except:
            print(str(text.encode('ascii', errors='replace')), end=end)


def call_tesseract(image_path: str, lang: str = "chi_sim", psm: int = 6) -> str:
    try:
        r = subprocess.run(
            [TESSERACT_EXE, "--tessdata-dir", TESSDATA_DIR,
             image_path, "stdout", "-l", lang, "--psm", str(psm)],
            capture_output=True, text=True, timeout=30,
            encoding='utf-8', errors='replace',
        )
        return r.stdout
    except:
        return ""


def ocr_fix_spaces(raw: str) -> str:
    """去掉 Tesseract 在中文间插入的空格"""
    text = re.sub(r'(?<=[\u4e00-\u9fff\d])\s+(?=[\u4e00-\u9fff\d])', '', raw)
    return text


def guess_subject_topic(text: str) -> Tuple[str, str]:
    if not text.strip():
        return "未知", "未知"
    scores = {}
    for subj, kws in SUBJECT_KW.items():
        s = sum(1 for kw in kws if kw in text)
        if s > 0:
            scores[subj] = s
    best_subj = max(scores, key=scores.get) if scores else "未知"
    topic_scores = {}
    for topic, kws in TOPIC_KW.get(best_subj, {}).items():
        s = sum(1 for kw in kws if kw in text)
        if s > 0:
            topic_scores[topic] = s
    best_topic = max(topic_scores, key=topic_scores.get) if topic_scores else "未知"
    return best_subj, best_topic


def detect_page_number(image_path: str) -> Tuple[int, str]:
    """返回 (页码, 'OCR'|'guess')"""
    try:
        from PIL import Image
        img = Image.open(image_path)
        w, h = img.size

        # 底部 12%
        crop = img.crop((0, int(h * 0.88), w, h))
        tmp = str(BASE / "_t.png")
        crop.save(tmp)
        t = call_tesseract(tmp, psm=7)
        if os.path.exists(tmp): os.remove(tmp)
        m = re.search(r'(\d+)\s*/\s*\d+', t)
        if m: return int(m.group(1)), 'OCR'
        m = re.search(r'[第]\s*(\d+)\s*[页]', t)
        if m: return int(m.group(1)), 'OCR'

        # 底部中央
        c2 = img.crop((int(w * 0.35), int(h * 0.85), int(w * 0.65), int(h * 0.97)))
        tmp2 = str(BASE / "_t2.png")
        c2.save(tmp2)
        t2 = call_tesseract(tmp2, psm=6)
        if os.path.exists(tmp2): os.remove(tmp2)
        m = re.search(r'(\d+)\s*/\s*\d+', t2)
        if m: return int(m.group(1)), 'OCR'
        m = re.search(r'[第]\s*(\d+)\s*[页]', t2)
        if m: return int(m.group(1)), 'OCR'

        # 全页末几行
        tf = call_tesseract(image_path, psm=6)
        for line in reversed(tf.strip().split('\n')[-10:]):
            m = re.search(r'(\d+)\s*/\s*\d+', line)
            if m: return int(m.group(1)), 'OCR'
            m = re.search(r'[第]\s*(\d+)\s*[页]', line)
            if m: return int(m.group(1)), 'OCR'
        for line in reversed(tf.strip().split('\n')[-5:]):
            m = re.match(r'^\s*(\d{1,4})\s*$', line.strip())
            if m and 1 <= int(m.group(1)) <= 500:
                return int(m.group(1)), 'OCR'
    except:
        pass
    return 0, 'guess'


def get_date(folder: Path) -> str:
    m = re.match(r'(\d{4}-\d{2}-\d{2})', folder.name)
    if m: return m.group(1)
    m = re.match(r'(\d{4}-\d{2}-\d{2})', folder.parent.name)
    if m: return m.group(1)
    from datetime import datetime
    return datetime.fromtimestamp(os.path.getmtime(folder)).strftime('%Y-%m-%d')


def load_config(folder: Path) -> dict:
    p = folder / "_config.json"
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except: pass
    return {}


def save_config(folder: Path, cfg: dict):
    with open(folder / "_config.json", "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get_images(folder: Path) -> List[Path]:
    exts = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif', '.webp'}
    return sorted([f for f in folder.iterdir()
                   if f.is_file() and f.suffix.lower() in exts],
                  key=lambda f: f.name)


def needs_rename(f: Path, mode: str) -> bool:
    n = f.stem
    if mode == "raw":
        return not re.match(r'\d{4}-\d{2}-\d{2}_.+_.+_第\d+页', n)
    return not re.match(r'错题_.+_.+_\d+', n)


# ===== 主流程 =====

def main():
    parser = argparse.ArgumentParser(description="原始素材重命名 Bot")
    parser.add_argument("--mode", choices=["raw", "mistake", "all"], default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", "-y", action="store_true")
    parser.add_argument("--folder", "-f", type=str, default="",
                        help="只处理指定日期（如 2026-07-14）")
    args = parser.parse_args()

    safe_print()
    safe_print("=" * 56)
    safe_print("  📚 原始素材 & 错题文件 重命名 Bot")
    safe_print("  引擎: Tesseract OCR | 无需 token")
    if args.dry_run:
        safe_print("  模式: 🔍 预览")
    safe_print("=" * 56)

    # 找文件夹
    folders = []
    if args.mode in ("raw", "all") and RAW_DIR.exists():
        for d in sorted(RAW_DIR.iterdir()):
            if d.is_dir() and re.match(r'\d{4}-\d{2}-\d{2}', d.name):
                if not args.folder or args.folder in d.name:
                    folders.append(("raw", d))
    if args.mode in ("mistake", "all") and MISTAKE_DIR.exists():
        for dd in sorted(MISTAKE_DIR.iterdir()):
            if args.folder and args.folder not in dd.name:
                continue
            sd = dd / "截图"
            if sd.is_dir():
                imgs = [f for f in sd.iterdir() if f.is_file() and
                        f.suffix.lower() in {'.jpg','.jpeg','.png','.bmp'}]
                if any(needs_rename(f, "mistake") for f in imgs):
                    folders.append(("mistake", sd))

    if not folders:
        safe_print("\n  📭 没有需要处理的文件（所有文件已规范命名）")
        return

    all_tasks = []

    for mode, folder_path in folders:
        date_str = get_date(folder_path)
        config = load_config(folder_path)
        all_files = get_images(folder_path)
        pending = [f for f in all_files if needs_rename(f, mode)]
        skipped = [f for f in all_files if not needs_rename(f, mode)]

        if not pending:
            continue

        label = folder_path.name
        if mode == "mistake":
            label = f"{folder_path.parent.name}/{folder_path.name}"

        safe_print(f"\n  {'─'*54}")
        safe_print(f"  📁 {label}  |  📅 {date_str}")
        safe_print(f"  ✅ 已规范 {len(skipped)} 个  |  ⚡ 待处理 {len(pending)} 个")

        # --- 自动检测科目/知识点 ---
        subject = config.get("subject", "")
        topic = config.get("topic", "")

        if not subject or not topic:
            raw_ocr = call_tesseract(str(pending[0]), psm=6)
            text = ocr_fix_spaces(raw_ocr)
            gs, gt = guess_subject_topic(text)
            if not subject:
                subject = gs
            if not topic:
                topic = gt
            config["subject"] = subject
            config["topic"] = topic
            # 预览模式不写盘；识别不出（未知）也不写，下次重新试
            if not args.dry_run and subject != "未知" and topic != "未知":
                save_config(folder_path, config)

        safe_print(f"  🤖 检测: {subject} / {topic}")

        # --- 确定序号（不再 OCR 页码，按文件名顺序编号）---
        entries = []
        if mode == "mistake":
            # 错题截图：按文件名顺序编号 01,02,03...
            for i, f in enumerate(pending, 1):
                entries.append((f, i, 'seq'))
            safe_print(f"  🔢 编号: 按顺序 01 ~ {len(entries):02d}")
        else:
            # 试卷整页：按文件名顺序编号（页码不重要，不识别）
            for i, f in enumerate(pending, 1):
                entries.append((f, i, 'seq'))
            safe_print(f"  🔢 编号: 按顺序 第1页 ~ 第{len(entries)}页（不 OCR 页码，按文件名排序）")

        # --- 生成重命名计划 ---
        safe_print()
        for f, pn, src in entries:
            icon = "✓" if src == 'OCR' else ("#" if src == 'seq' else "?")
            if mode == "raw":
                # 重名时自动往后找空位
                n = pn
                nn = f"{date_str}_{subject}_{topic}_第{n}页{f.suffix}"
                while (folder_path / nn).exists():
                    n += 1
                    nn = f"{date_str}_{subject}_{topic}_第{n}页{f.suffix}"
            else:
                n = pn
                nn = f"错题_{subject}_{topic}_{n:02d}{f.suffix}"
                while (folder_path / nn).exists():
                    n += 1
                    nn = f"错题_{subject}_{topic}_{n:02d}{f.suffix}"
            all_tasks.append((folder_path, f, nn))
            safe_print(f"  {icon} {f.name}")
            safe_print(f"    -> {nn}")

    if not all_tasks:
        safe_print("\n  📭 没有需要重命名的文件")
        return

    # 统一确认
    safe_print(f"\n  {'─'*54}")
    safe_print(f"  共 {len(all_tasks)} 个文件待重命名")

    if args.dry_run:
        safe_print("  🔍 预览模式，文件未修改")
        return

    if args.yes:
        safe_print("  ⚡ 自动模式，直接执行")
    else:
        ans = input("  >>> 输入 y 确认执行，其他键取消: ").strip().lower()
        if ans != 'y':
            safe_print("  已取消。")
            return

    renamed = 0
    for folder_path, f, nn in all_tasks:
        try:
            os.rename(str(f), str(folder_path / nn))
            renamed += 1
            safe_print(f"  ✓ {nn}")
        except Exception as e:
            safe_print(f"  ✗ {f.name}: {e}")

    safe_print(f"\n  ✅ 完成! {renamed}/{len(all_tasks)} 个文件已重命名")


if __name__ == "__main__":
    main()
