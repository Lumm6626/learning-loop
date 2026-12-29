# -*- coding: utf-8 -*-
"""
🖼️ 试卷还原（paper_restore）
==========================================================
把拍下来 / 截下来的题目配图处理成「白底黑字」的干净图，用于印到错题集：

  1) 去掉红笔批改痕迹（红笔圈/叉/斜线 → 修补成背景）
  2) 平场校正：去掉拍照的阴影、光照不均（除以背景估计）
  3) 提对比：自动找黑白点 → 拉伸
  4) 二值化（自适应阈值）→ 像扫描件一样干净
  5) 轻微锐化 + 白边 → 打印不糊边

用法（CLI）:
  python scripts/paper_restore.py <图片> [-o 输出.png] [--mode scan|gray] [--no-red]
"""

import argparse
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass


def _red_mask(bgr):
    """红笔痕迹的掩码（HSV 红 + RGB 差值，两个口径取并集）"""
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    m1 = (((h <= 12) | (h >= 168)) & (s >= 70) & (v >= 60))
    b, g, r = bgr[..., 0].astype(int), bgr[..., 1].astype(int), bgr[..., 2].astype(int)
    m2 = (r > 120) & (r - g > 45) & (r - b > 45)
    mask = (m1 | m2).astype(np.uint8) * 255
    # 稍微膨胀，把红笔边缘的抗锯齿也吃掉
    k = max(3, int(min(bgr.shape[:2]) * 0.006) | 1)
    mask = cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=1)
    return mask


def _flat_field(gray):
    """平场校正：把不均的光照 / 阴影压平（背景→接近 255）"""
    import cv2
    import numpy as np

    h, w = gray.shape[:2]
    k = max(15, (min(h, w) // 14) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 3.0)
    bg = np.maximum(bg, 1).astype(np.float32)
    flat = np.clip(gray.astype(np.float32) * 255.0 / bg, 0, 255).astype(np.uint8)
    return flat


def _fill_with_background(bgr, mask):
    """红笔区域用「局部背景色」填掉（比 inpaint 干净，不会留灰痕）"""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    k = max(21, (min(gray.shape[:2]) // 8) | 1)
    # 中值/形态学估计背景（红笔区域不参与）
    m = (mask == 0).astype(np.uint8)
    bg = cv2.bitwise_and(gray, gray, mask=m)
    w = cv2.GaussianBlur(m.astype(np.float32), (0, 0), k / 2.5)
    bg = cv2.GaussianBlur(bg.astype(np.float32), (0, 0), k / 2.5)
    bg = bg / np.maximum(w, 1e-3)
    bg = np.clip(bg, 0, 255).astype(np.uint8)
    out = np.where(mask > 0, bg, gray)
    return out.astype(np.uint8)


def _despeckle(binary):
    """去掉二值化后的小噪点 / 灰斑（连通域面积太小的直接变白）"""
    import cv2
    import numpy as np

    inv = 255 - binary                       # 黑字→前景
    n, lab, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
    h, w = binary.shape[:2]
    min_area = max(6, int(h * w * 0.00002))
    out = binary.copy()
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_area:
            out[lab == i] = 255
    return out


def _long_lines_mask(gray_src, red_mask):
    """从原图（未去红）提取「长横线 / 长竖线」（表格框、数轴、几何边）

    红笔斜线/圈不是横竖长结构，不会被当成线；压在红笔下面的表格线能靠这一步补回来。
    """
    import cv2
    import numpy as np

    h, w = gray_src.shape[:2]
    # 在去红前的图上做自适应二值化（红笔像素也是暗的，能保住被压住的线）
    block = max(31, (min(h, w) // 8) | 1)
    bin0 = cv2.adaptiveThreshold(gray_src, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, block, 8)
    inv = 255 - bin0                     # 暗→前景 255
    # 把红笔像素去掉（不然红圈弧线也会被当线）
    rm = cv2.dilate(red_mask, np.ones((5, 5), np.uint8)) if red_mask is not None else None
    if rm is not None and rm.any():
        inv[rm > 0] = 0
    klen = max(25, int(min(h, w) * 0.18) | 1)
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, np.ones((1, klen), np.uint8))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, np.ones((klen, 1), np.uint8))
    lines = cv2.bitwise_or(horiz, vert)
    # 红笔盖章处的小洞 → 沿线方向闭运算接上（只对已确认是线的像素）
    lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((1, 31), np.uint8))
    lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((31, 1), np.uint8))
    return 255 - lines                   # 返回白底黑线的「线图」（黑=线）


def restore_array(bgr, mode="scan", remove_red=True, pad=14):
    """核心：BGR 数组 → 还原后的 BGR 数组"""
    import cv2
    import numpy as np

    img = bgr
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    red_mask = None
    if remove_red:
        try:
            red_mask = _red_mask(img)
            if red_mask.any():
                gray = _fill_with_background(img, red_mask)
        except Exception:
            red_mask = None

    flat = _flat_field(gray)

    # 自动黑白点（用分位数，避免被少数噪点/污渍带偏）
    lo = float(np.percentile(flat, 2))
    hi = float(np.percentile(flat, 80))
    if hi - lo < 20:
        hi = min(255.0, lo + 60)
    stretched = np.clip((flat.astype(np.float32) - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)

    if mode == "gray":
        out = stretched
    else:
        # 自适应二值化（块大小按图宽自适应）→ 黑字白底
        h, w = stretched.shape[:2]
        block = max(31, (min(h, w) // 8) | 1)
        C = 8
        binimg = cv2.adaptiveThreshold(
            stretched, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, C)
        # 长线修复：表格框 / 数轴 / 几何边从原图补回来（即使被红笔压过）
        try:
            lines_m = _long_lines_mask(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), red_mask)
            binimg = cv2.bitwise_and(binimg, lines_m)
        except Exception:
            pass
        binimg = _despeckle(binimg)          # 清掉灰斑 / 噪点
        # 轻微模糊：边缘不要锯齿（打印更自然）
        out = cv2.GaussianBlur(binimg, (0, 0), 0.6)

    # 轻微锐化（unsharp）
    try:
        blur = cv2.GaussianBlur(out, (0, 0), 1.2)
        out = cv2.addWeighted(out, 1.35, blur, -0.35, 0)
    except Exception:
        pass

    if pad:
        out = cv2.copyMakeBorder(out, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)

    # 小图放大一点（打印清晰）
    h, w = out.shape[:2]
    if w < 900:
        sc = 900.0 / w
        out = cv2.resize(out, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_CUBIC)

    return cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)


def restore_file(src, dst=None, mode="scan", remove_red=True) -> Path:
    """还原一张图；src 是图片路径，dst 不传则写 `<名字>_clean.png`"""
    import cv2

    src = Path(src)
    if dst is None:
        dst = src.with_name(src.stem + "_clean.png")
    dst = Path(dst)
    img = cv2.imdecode(np_fromfile(src), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"图片读不开: {src}")
    out = restore_array(img, mode=mode, remove_red=remove_red)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".png", out)[1].tofile(str(dst))
    return dst


def np_fromfile(path: Path):
    """用 numpy 读字节（cv2.imread 在 Windows 上读不了中文路径）"""
    import numpy as np

    return np.frombuffer(Path(path).read_bytes(), dtype=np.uint8)


def _date_docs(date: str):
    """该日期最新一份 错题数据_*.json 的路径 + 内容"""
    import json
    d = BASE / "02_错题文件" / date / "文档"
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    if not files:
        return None, None
    p = files[-1]
    return p, json.loads(p.read_text(encoding="utf-8"))


def clean_date(date: str, rebuild: bool = True, mode: str = "scan") -> dict:
    """把某日期错题里用到的配图全部还原（原地替换，原图备份为 *_raw.png）"""
    import json
    import shutil

    jp, data = _date_docs(date)
    if not jp:
        return {"date": date, "cleaned": 0, "error": "没有 错题数据_*.json"}
    docs = jp.parent
    qs = data.get("questions") or []
    done, skipped = 0, 0
    seen = set()
    for q in qs:
        rels = [q.get("_diagram_image"), q.get("_diagram_restored")]
        for rel in rels:
            if not rel or "_重绘" in rel or rel in seen:
                continue
            seen.add(rel)
            p = docs / rel
            if not p.exists():
                continue
            if str(q.get("_diagram_clean")) == "1":
                skipped += 1
                continue
            raw = p.with_name(p.stem + "_raw" + p.suffix)
            try:
                if not raw.exists():
                    shutil.copy2(p, raw)
                restore_file(p, p, mode=mode)
                q["_diagram_clean"] = "1"
                done += 1
            except Exception as e:
                print(f"  ! {p.name} 还原失败: {e}")
    # 红框题的 _crop_image（本身就是配图）也一并还原
    for q in qs:
        rel = q.get("_crop_image")
        if not rel or q.get("_shot_image"):
            continue
        p = docs / rel
        if not p.exists() or p.stem.endswith("_raw"):
            continue
        if str(q.get("_crop_clean")) == "1":
            continue
        raw = p.with_name(p.stem + "_raw" + p.suffix)
        try:
            if not raw.exists():
                shutil.copy2(p, raw)
            restore_file(p, p, mode=mode)
            q["_crop_clean"] = "1"
            done += 1
        except Exception as e:
            print(f"  ! {p.name} 还原失败: {e}")

    if done:
        jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if rebuild and done + skipped:
        import pipeline as PL
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        PL.write_mistake_docs(qs, docs, ts)
    return {"date": date, "cleaned": done, "skipped": skipped, "json": jp.name}


def main():
    ap = argparse.ArgumentParser(description="试卷还原：去红笔 + 漂白底 + 提对比 + 二值化")
    ap.add_argument("src", nargs="?", default="", help="源图片（或图片文件夹）")
    ap.add_argument("-o", "--out", default="", help="输出 png（默认 <原名>_clean.png）")
    ap.add_argument("--mode", choices=["scan", "gray"], default="scan",
                    help="scan=二值化白底黑字（默认）；gray=只提对比保留灰阶")
    ap.add_argument("--no-red", action="store_true", help="不去红笔")
    ap.add_argument("--date", default="", help="按日期批量还原（读 错题数据_*.json 里的配图）")
    ap.add_argument("--no-rebuild", action="store_true", help="批量时不重建 docx")
    ap.add_argument("--force", action="store_true", help="批量时从 *_raw.png 重新还原")
    args = ap.parse_args()

    if args.date:
        if args.force:
            # 从 raw 备份重新跑一遍还原
            import json
            d = BASE / "02_错题文件" / args.date / "文档"
            files = sorted(d.glob("错题数据_*.json"))
            if files:
                data = json.loads(files[-1].read_text(encoding="utf-8"))
                for q in data.get("questions") or []:
                    for key in ("_diagram_image", "_diagram_restored", "_crop_image"):
                        rel = q.get(key)
                        if not rel or "_重绘" in rel:
                            continue
                        p = d / rel
                        raw = p.with_name(p.stem + "_raw" + p.suffix)
                        if raw.exists():
                            import shutil
                            shutil.copy2(raw, p)
                    q.pop("_diagram_clean", None)
                    q.pop("_crop_clean", None)
                files[-1].write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        r = clean_date(args.date, rebuild=not args.no_rebuild, mode=args.mode)
        print("✅" if not r.get("error") else "❌", r)
        return 0 if not r.get("error") else 1

    if not args.src:
        ap.error("需要 src 或 --date")
    src = Path(args.src)
    if src.is_dir():
        n = 0
        for f in sorted(src.iterdir()):
            if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
                restore_file(f, None, mode=args.mode, remove_red=not args.no_red)
                n += 1
        print(f"✅ 已还原 {n} 张（另存 *_clean.png）")
        return 0
    out = restore_file(src, args.out or None, mode=args.mode, remove_red=not args.no_red)
    print(f"✅ 已还原 → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
