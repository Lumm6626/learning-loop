# -*- coding: utf-8 -*-
"""本地红笔定位 + 题目区域分割（纯 OpenCV，0 token）

思路（比 detect_red_regions 的"膨胀 15x15 两次"稳得多）：
1. HSV 提取红笔像素 → 先开运算去噪，**不做过度膨胀**（避免相邻题合并成巨框）
2. 按行投影找「红笔带」（连续的含红行，允许小间隙）→ 每个带 ≈ 一处批改
3. 按行投影找「印刷文字块」（含黑墨的行分组）→ 每块 ≈ 一行/一段题目文字
4. 每个红笔带向上/向下吸附相邻文字块（间隙 < 阈值才算同一题）→ 并集 = 题目区域
5. 过滤：区域过高（>55% 页高，说明误合并）、过扁且横跨整页（红笔划线/页眉）

用法：
  python scripts/red_regions.py <日期>            # 打印每页区域数
  python scripts/red_regions.py <日期> --vis      # 出一张可视化总览图供人眼校验
"""
import sys
import argparse
from pathlib import Path

import numpy as np
import cv2
from PIL import Image, ImageDraw

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent.parent
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _bgr(path: Path):
    """读图（避开 OpenCV 的中文路径问题）"""
    data = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise OSError(f"无法读取 {path.name}")
    return img


def _red_mask(img) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m1 = cv2.inRange(hsv, np.array([0, 60, 60]), np.array([10, 255, 255]))
    m2 = cv2.inRange(hsv, np.array([170, 60, 60]), np.array([180, 255, 255]))
    mask = cv2.bitwise_or(m1, m2)
    # 开运算去孤立噪点；再用小核闭一下，连接同一笔画的断点（**不做大膨胀**）
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    return mask


def _ink_rows(img) -> np.ndarray:
    """每行"有印刷黑字"的强度（0~1），用于切分文字块"""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dark = (gray < 170).astype(np.uint8)
    return dark.sum(axis=1) / dark.shape[1]


def _bands(flags: np.ndarray, min_len: int, gap: int):
    """把布尔行序列切成连续带 [(start, end), ...]，允许 gap 行的空隙"""
    bands, start, last = [], -1, -1
    for i, f in enumerate(flags):
        if f:
            if start < 0:
                start = i
            last = i
        elif start >= 0 and i - last > gap:
            if last - start >= min_len:
                bands.append((start, last))
            start = -1
    if start >= 0 and last - start >= min_len:
        bands.append((start, last))
    return bands


def detect(path: Path, max_h_ratio: float = 0.55):
    """返回 [{'x1','y1','x2','y2','red'}]，坐标归一化 0~1，按 y1 排序"""
    img = _bgr(path)
    h, w = img.shape[:2]
    red = _red_mask(img)
    red_rows = red.sum(axis=1) / w          # 每行红像素占比
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    ink_cols_cache = {}
    ink = _ink_rows(img)                     # 每行黑字占比

    red_bands = _bands(red_rows > 0.004, min_len=2, gap=max(3, h // 300))
    if not red_bands:
        return []
    ink_blocks = _bands(ink > 0.008, min_len=2, gap=max(4, h // 260))

    out = []
    for y1, y2 in red_bands:
        # 该带内红像素的横向范围
        band_red = red[y1:y2 + 1]
        cols = np.where(band_red.sum(axis=0) > 0)[0]
        if cols.size == 0:
            continue
        x1, x2 = int(cols.min()), int(cols.max())

        # 过滤：横跨整页又很扁 → 红笔划线 / 页眉线，不是题目框
        band_h = y2 - y1
        if band_h < h * 0.012 and (x2 - x1) > w * 0.85:
            continue

        # 吸附相邻文字块：块与红带间隙 < 阈值就算同一题
        tol = max(band_h * 0.7, h * 0.02)
        gy1, gy2 = y1, y2
        for b1, b2 in ink_blocks:
            if b2 < gy1 - tol or b1 > gy2 + tol:
                continue
            if b1 >= gy1 - tol and b1 <= gy2 + tol:
                gy1 = min(gy1, b1)
            if b2 >= gy1 - tol and b2 <= gy2 + tol:
                gy2 = max(gy2, b2)
        # 再横向吸附：块内的黑字范围（题干往往比红圈宽）
        gx1, gx2 = x1, x2
        for b1, b2 in ink_blocks:
            if b2 < gy1 or b1 > gy2:
                continue
            key = (b1, b2)
            if key not in ink_cols_cache:
                ink_cols_cache[key] = np.where((gray[b1:b2 + 1] < 170).sum(axis=0) > 0)[0]
            c = ink_cols_cache[key]
            if c.size:
                gx1, gx2 = min(gx1, int(c.min())), max(gx2, int(c.max()))

        # 保底高度：红笔可能只是个勾/小圈/下划线，题干在上下邻近行
        min_h = h * 0.045
        for _ in range(3):
            if (gy2 - gy1) >= min_h:
                break
            grew = False
            for b1, b2 in ink_blocks:
                if 0 <= gy1 - b2 <= h * 0.035:        # 上方邻近文字块
                    gy1, grew = b1, True
                elif 0 <= b1 - gy2 <= h * 0.035:      # 下方邻近文字块
                    gy2, grew = b2, True
                if (gy2 - gy1) >= min_h:
                    break
            if not grew:
                gy1 = max(0, gy1 - int(h * 0.02))
                gy2 = min(h, gy2 + int(h * 0.02))
                break

        # 过滤误合并：占页面过高
        if (gy2 - gy1) > h * max_h_ratio:
            gy1, gy2 = max(0, y1 - int(h * 0.02)), min(h, y2 + int(h * 0.02))

        pad_x, pad_y = int(w * 0.015), int(h * 0.008)
        out.append({
            "x1": max(0.0, (gx1 - pad_x) / w),
            "y1": max(0.0, (gy1 - pad_y) / h),
            "x2": min(1.0, (gx2 + pad_x) / w),
            "y2": min(1.0, (gy2 + pad_y) / h),
            "red": float(red_rows[y1:y2 + 1].mean()),
        })

    out.sort(key=lambda r: r["y1"])
    return _merge(out, h)


def _merge(regions, h: int, overlap_ratio: float = 0.55):
    """后处理：丢页边噪点 + 合并重叠区域（一个红带吸了多个文字块时会重叠）"""
    kept = []
    for r in regions:
        rh = r["y2"] - r["y1"]
        # 页顶/页底极扁条 = 红笔划线、页码、噪点
        if rh < 0.02 and (r["y2"] > 0.96 or r["y1"] < 0.02):
            continue
        # 页脚红笔（贴底边且不足 5% 页高）= 噪点，不是题目
        if r["y2"] >= 0.985 and rh < 0.05:
            continue
        kept.append(r)
    kept.sort(key=lambda r: r["y1"])

    merged = []
    for r in kept:
        if merged:
            p = merged[-1]
            ov = min(p["y2"], r["y2"]) - max(p["y1"], r["y1"])
            small = min(p["y2"] - p["y1"], r["y2"] - r["y1"])
            if small > 0 and ov / small >= overlap_ratio:
                p["x1"] = min(p["x1"], r["x1"])
                p["y1"] = min(p["y1"], r["y1"])
                p["x2"] = max(p["x2"], r["x2"])
                p["y2"] = max(p["y2"], r["y2"])
                p["red"] = max(p["red"], r["red"])
                continue
        merged.append(dict(r))
    return merged


def crop(path: Path, r: dict, dst: Path, max_side: int = 1400) -> Path:
    """按区域裁剪并保存

    max_side: 长边上限。输入 token 主要看图片像素，1400px 宽足够看清
    一行 30~50 字的题干（每字 ~30px），再大只是烧 token。
    """
    im = Image.open(path)
    W, H = im.size
    box = (int(r["x1"] * W), int(r["y1"] * H), int(r["x2"] * W), int(r["y2"] * H))
    im2 = im.crop(box).convert("RGB")
    if max(im2.size) > max_side:
        sc = max_side / max(im2.size)
        im2 = im2.resize((max(1, int(im2.width * sc)), max(1, int(im2.height * sc))),
                         Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im2.save(dst, quality=88)
    return dst


def main():
    ap = argparse.ArgumentParser(description="本地红笔定位（0 token）")
    ap.add_argument("date", help="如 2026-12-04")
    ap.add_argument("--vis", action="store_true", help="输出可视化总览图")
    ap.add_argument("--src", default="", help="图片目录（默认 02_错题文件/<日期>）")
    args = ap.parse_args()

    src = Path(args.src) if args.src else BASE / "02_错题文件" / args.date
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in IMAGE_EXTS)
    total = 0
    regions_by_file = {}
    for f in files:
        rs = detect(f)
        regions_by_file[f.name] = rs
        total += len(rs)
        print(f"{f.name[-24:]}: {len(rs)} 题 "
              + " ".join(f"[{r['y1']:.2f}-{r['y2']:.2f} x{r['x1']:.2f}-{r['x2']:.2f}]" for r in rs))
    print(f"\n合计 {total} 个题目区域 / {len(files)} 页（平均 {total / max(1, len(files)):.1f}）")

    if args.vis:
        TW, TH, COLS, PAD = 360, 470, 6, 22
        rows = (len(files) + COLS - 1) // COLS
        sheet = Image.new("RGB", (COLS * TW, rows * (TH + PAD)), "white")
        dr = ImageDraw.Draw(sheet)
        for i, f in enumerate(files):
            rs = regions_by_file[f.name]
            im = Image.open(f).convert("RGB")
            W, H = im.size
            im.thumbnail((TW - 8, TH - 8), Image.LANCZOS)
            sc = im.width / W
            dd = ImageDraw.Draw(im)
            for k, r in enumerate(rs, 1):
                dd.rectangle([r["x1"] * W * sc, r["y1"] * H * sc, r["x2"] * W * sc, r["y2"] * H * sc],
                             outline=(0, 200, 255), width=3)
                dd.text((r["x1"] * W * sc + 2, max(0, r["y1"] * H * sc - 14)),
                        str(k), fill=(0, 120, 255))
            x, y = (i % COLS) * TW + 4, (i // COLS) * (TH + PAD) + PAD
            sheet.paste(im, (x, y))
            dr.text((x, y - 15), f"{i + 1} {f.name[-13:-5]} n={len(rs)}", fill="black")
        out = BASE / f"_vis_{args.date.replace('-', '')}.jpg"
        sheet.save(out, quality=85)
        print(f"可视化: {out.name}  {sheet.size}  {out.stat().st_size // 1024}KB")


if __name__ == "__main__":
    main()
