# -*- coding: utf-8 -*-
"""
🖌️ diagram_redraw — 让 AI 把配图（表格 / 数轴 / 几何图 / 函数图）重绘成 SVG → PNG
==========================================================
用途：把拍下来的配图变成「像原图一样、但是矢量重绘」的干净插图，印到错题集里。

流程：
  1) 看图 → 视觉模型输出 SVG 代码（白底黑线，文字/数字/标注照抄原图）
  2) SVG → 无头 Chrome 截图为 PNG（2 倍分辨率）
  3) 保存为 <stem>_重绘.png

用法:
  python scripts/diagram_redraw.py <图片> [-o 输出.png] [--scale 2]
"""

import argparse
import base64
import os
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

PROMPT_SVG = r"""你是一位专业的数学插图绘图员。用户给你一张数学题的配图（表格 / 数轴 / 几何图 / 函数图像 / 统计图）。

请把这张图**重绘成一张 SVG 矢量图**，要求与原图内容一致：

1. **只输出 SVG 代码**（`<svg ...>...</svg>`），不要任何解释文字、不要 Markdown 代码围栏。
2. 白底（#fff）、黑线黑字（#000）；线条用 stroke-width="2" 左右，清楚可读。
3. **文字 / 数字 / 字母标注必须照抄原图，一个都不能错、一个都不能漏**
   （例如 −6、12、A、B、M、N、C、D、3 元、2.6 元……）。
   - **数字后面的单位必须照抄**：m、cm、km、°、元、分钟……（原图写 200m 就写 200m，不许只写 200）。
   - **字母标注（A、B、C、D…）一个都不能少**，尤其图形角上的顶点标注。
4. 表格：用 <rect>/<line> 画**封闭表格** —— 上、下、左、右四条外框线必须画全并连通，
   行间横线、列间竖线也要连通；每个单元格的文字居中放好；行列数与原图一致。
5. 数轴 / 几何图：点、线段、直线、箭头、字母标注的相对位置要与原图一致；比例尽量还原。
   **数轴 / 直线必须是一条连续的直线（一个 <line> 从左画到右，不要中间断开/分段）**；
   表格边框必须闭合；线宽统一 2px。
6. 不要画任何红笔批改痕迹（原图上的红色圈/叉/斜线属于批改，不要还原）。
   **也不要还原手写笔迹**（铅笔/蓝笔写的答案、勾、圈、涂改）——只画印刷体内容；
   表格单元格里的数字/文字照抄原图印刷内容。
7. 尺寸：`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {H}" width="800" height="{H}">`，
   H 按原图宽高比算（原图宽度 {W}、高度 {H0} → H = round(800 * H0 / W)），留一点白边。
8. 字体：`font-family="Microsoft YaHei, SimHei, Arial, sans-serif"`，字号按原图比例（表格文字大约 20~26px）。
9. **看不清 / 被裁掉 / 模糊的部分，绝对不要凭空编造**（不要补表格、不要补线条、不要猜文字）：
   - 那部分就不画（留白），宁缺毋滥；
   - 只画原图上能清楚看到的印刷内容；
   - 扫描噪点、墨渍、手写笔迹不要画。

【这道题的题干（图上标注的字母 / 数字 / 单位必须与题干一致；题干里没有的不要编）】
{QUESTION}

{REF_NOTE}
{FEEDBACK}
只输出 SVG。"""


def _find_chrome():
    for p in CHROME_CANDIDATES:
        if Path(p).exists():
            return p
    return ""


def _img_size(src: Path):
    from PIL import Image
    with Image.open(src) as im:
        return im.size


def _compose_vertical(top: Path, bottom: Path, dst: Path, width: int = 1200) -> Path:
    """上下拼图：上=整题截图，下=配图裁剪（太宽缩到 1200）"""
    from PIL import Image

    ims = []
    for pth in (top, bottom):
        im = Image.open(pth).convert("RGB")
        if im.width > width:
            im = im.resize((width, max(1, int(im.height * width / im.width))), Image.LANCZOS)
        ims.append(im)
    gap = 16
    W = max(i.width for i in ims)
    H = sum(i.height for i in ims) + gap
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    y = 0
    for i in ims:
        canvas.paste(i, (0, y))
        y += i.height + gap
    canvas.save(dst, quality=92)
    return dst


def _compose_side_by_side(left: Path, right: Path, dst: Path, height: int = 520) -> Path:
    """左右拼图：左=原配图，右=重绘结果（QA 对比用）"""
    from PIL import Image

    ims = []
    for pth in (left, right):
        im = Image.open(pth).convert("RGB")
        if im.height > height:
            im = im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS)
        ims.append(im)
    gap = 16
    H = max(i.height for i in ims)
    W = sum(i.width for i in ims) + gap
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    x = 0
    for i in ims:
        canvas.paste(i, (x, 0))
        x += i.width + gap
    canvas.save(dst, quality=92)
    return dst


def _fill_prompt(question_text: str, reference, w: int, h: int, feedback: str) -> str:
    prompt = (PROMPT_SVG.replace("{W}", str(w)).replace("{H0}", str(h))
              .replace("{H}", str(max(120, int(round(800 * h / max(1, w)))))))
    prompt = prompt.replace("{QUESTION}", (question_text or "（未提供，按图片内容）")[:1200])
    if reference is not None:
        prompt = prompt.replace("{REF_NOTE}",
            "【参考图说明】图片分上下两半：**上半 = 整道题的原截图**（完整图形，可能带题干文字），"
            "**下半 = 配图裁剪**（可能偏紧或带少量文字）。请**以完整图形为准**重绘配图，"
            "只画配图本身和它的标注，不要把题干文字画进去。")
    else:
        prompt = prompt.replace("{REF_NOTE}", "")
    prompt = prompt.replace("{FEEDBACK}",
                            (f"【上一版的问题，必须修正】{feedback}" if feedback else ""))
    return prompt


def ask_svg(client, model, src: Path, question_text: str = "",
            reference: Path = None, feedback: str = "") -> str:
    """调视觉模型 → SVG 字符串；可带整题原截图作参考、可带上一版问题的反馈"""
    import tempfile

    w, h = _img_size(src)
    prompt = _fill_prompt(question_text, reference, w, h, feedback)
    if reference is not None and Path(reference).exists():
        tmp = Path(tempfile.gettempdir()) / f"_ll_ref_{os.getpid()}_{abs(hash(str(src))) % 99997}.jpg"
        try:
            _compose_vertical(Path(reference), src, tmp)
            b64 = base64.b64encode(tmp.read_bytes()).decode()
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    else:
        b64 = base64.b64encode(Path(src).read_bytes()).decode()

    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}],
        max_tokens=12000,
        temperature=0.1,
    )
    text = (resp.choices[0].message.content or "").strip()
    m = re.search(r"<svg[\s\S]*?</svg>", text, flags=re.I)
    if m:
        return m.group(0)
    m2 = re.search(r"<svg[\s\S]*", text, flags=re.I)
    if m2:
        return m2.group(0).rstrip() + "</svg>"
    raise RuntimeError(f"模型没返回 SVG（前 120 字）：{text[:120]}")


QA_PROMPT = r"""你是数学插图质检员。图片左右两半：**左 = 原题配图**（试卷还原的截图，可能有墨渍/手写/模糊），**右 = AI 重绘的图**。

题干如下（图上字母/数字/单位应与题干一致）：
{QUESTION}

请对照检查右图（重绘）是否**完整且准确**：
1. 左图里能看清的**印刷内容**——字母标注、数字、单位（m / cm / ° / 元…）右图是否都有、都没抄错？
2. 右图有没有**多画**：多余的线条/外接矩形/辅助构造线/图形/文字？
3. 形状、点位关系是否与左图一致（比例合理即可）？
4. 左图模糊看不清、无法核对的部分，如实标注为"无法核对"。
5. **重要**：左图上若有学生手写/作答痕迹（粗黑路线、涂改、打勾、铅笔字），那是答案，
   重绘图**不应照抄**，不要因此判 right 图缺失（只在"印刷内容"缺失时才填 missing）。

严格只输出 JSON（不要多余文字）：
```json
{"ok": true, "missing": [], "wrong": [], "extra": []}
```
如果完全正确：`{"ok": true, "missing": [], "wrong": [], "extra": []}`。"""


def qa_redraw(client, model, crop: Path, redraw: Path, question_text: str = ""):
    """重绘自检：对照原配图 + 题干，返回 (ok, 说明)"""
    import json as _json
    import tempfile

    tmp = Path(tempfile.gettempdir()) / f"_ll_qa_{os.getpid()}_{abs(hash(str(crop))) % 99997}.jpg"
    try:
        _compose_side_by_side(Path(crop), Path(redraw), tmp)
        b64 = base64.b64encode(tmp.read_bytes()).decode()
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    prompt = QA_PROMPT.replace("{QUESTION}", (question_text or "（未提供）")[:1200])
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}],
            max_tokens=1200,
            temperature=0.1,
        )
        raw = (resp.choices[0].message.content or "").strip()
    except Exception:
        return True, ""
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return True, ""
    try:
        d = _json.loads(m.group(0))
    except Exception:
        return True, ""
    if d.get("ok"):
        return True, ""
    parts = []
    for k in ("missing", "wrong", "extra"):
        v = d.get(k) or []
        if v and not all("无法核对" in str(x) for x in v):
            parts.append(f"{k}: " + "、".join(str(x) for x in v[:6]))
    if not parts:
        return True, ""
    return False, "；".join(parts)[:400]


def render_svg_to_png(svg: str, dst: Path, scale: float = 2.0) -> Path:
    """SVG → PNG（无头 Chrome 截图；中文/字体渲染最稳）"""
    chrome = _find_chrome()
    if not chrome:
        raise RuntimeError("找不到 Chrome/Edge，无法渲染 SVG")
    m = re.search(r'viewBox="([\d\.\s]+)"', svg)
    if m:
        parts = [float(x) for x in m.group(1).split()]
        w, h = max(60, parts[2]), max(40, parts[3])
    else:
        w, h = 800, 400
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>html,body{{margin:0;padding:0;background:#fff}} svg{{display:block;width:{w}px;height:{h}px}}</style>
</head><body>{svg}</body></html>"""
    with tempfile.TemporaryDirectory() as td:
        hp = Path(td) / "d.html"
        hp.write_text(html, encoding="utf-8")
        shot = Path(td) / "shot.png"
        cmd = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--default-background-color=FFFFFFFF",
               f"--force-device-scale-factor={scale}",
               f"--window-size={int(w)},{int(h)}",
               f"--screenshot={shot}", hp.as_uri()]
        r = subprocess.run(cmd, capture_output=True, timeout=90)
        if not shot.exists():
            raise RuntimeError(f"Chrome 渲染失败: {(r.stderr or b'')[-200:]!r}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(shot.read_bytes())
    return dst


def bridge_line_gaps(png_path: Path, max_gap_ratio: float = 0.08) -> int:
    """把重绘图里「同一条长横线」上的小缺口接上（例如数轴被拆成两段 line 的情况）

    只处理「暗像素超过宽度 25%」的行（= 真正的长线），不会误连文字。
    返回补上的缺口数量。
    """
    import numpy as np
    from PIL import Image, ImageDraw

    im = Image.open(png_path).convert("L")
    a = np.asarray(im).astype(int)
    h, w = a.shape
    dark = a < 150
    fixed = 0
    draw = ImageDraw.Draw(im)
    rows = [y for y in range(h) if dark[y].sum() > w * 0.25]
    if not rows:
        return 0
    # 相邻行归并成线带，取线带中间行
    bands, cur = [], [rows[0]]
    for y in rows[1:]:
        if y - cur[-1] <= 3:
            cur.append(y)
        else:
            bands.append(cur); cur = [y]
    bands.append(cur)
    for band in bands:
        y = band[len(band) // 2]
        xs = np.where(dark[y])[0]
        if len(xs) < 2:
            continue
        # 段
        segs, st = [], xs[0]
        prev = xs[0]
        for x in xs[1:]:
            if x - prev > 1:
                segs.append((st, prev)); st = x
            prev = x
        segs.append((st, prev))
        segs = [sg for sg in segs if sg[1] - sg[0] >= w * 0.02]
        for i in range(len(segs) - 1):
            g0, g1 = segs[i][1] + 1, segs[i + 1][0] - 1
            if 0 < g1 - g0 <= w * max_gap_ratio:
                draw.line([(g0, y), (g1, y)], fill=0, width=max(2, len(band) // 2))
                fixed += 1
    if fixed:
        im.save(png_path)
    return fixed


def fix_table_border(png_path: Path, min_v: int = 1) -> int:
    """表格外框补齐：若图里有一组长竖线/长横线（=表格网格）但缺上/下/左/右边线，就补成闭合矩形

    只处理「长竖线 >= min_v 条，且它们纵向贯通（>40% 图高）」的图（=表格），不会碰数轴/几何图。
    返回补上的边数。
    """
    import numpy as np
    from PIL import Image, ImageDraw

    im = Image.open(png_path).convert("L")
    a = np.asarray(im).astype(int)
    h, w = a.shape
    dark = a < 128
    # 长竖线列（按 x 聚类）
    colcnt = dark.sum(axis=0)
    vcols = [x for x in range(w) if colcnt[x] > h * 0.40]
    if len(vcols) < min_v:
        return 0
    groups, cur = [], [vcols[0]]
    for x in vcols[1:]:
        if x - cur[-1] <= 2:
            cur.append(x)
        else:
            groups.append(cur); cur = [x]
    groups.append(cur)
    xs = [g[len(g) // 2] for g in groups]
    if len(xs) < 2:
        return 0
    x0, x1 = xs[0], xs[-1]
    # 竖线的纵向范围 = 表格上下边界
    ys_all = np.where(dark[:, xs[0]:xs[-1] + 1].any(axis=1))[0]
    y0, y1 = int(ys_all.min()), int(ys_all.max())
    fixed = 0
    draw = ImageDraw.Draw(im)
    for y in (y0, y1):
        seg = dark[max(0, y - 2):y + 3, x0:x1 + 1]
        cov = seg.any(axis=0).mean() if seg.size else 0
        if cov < 0.9:
            draw.line([(x0, y), (x1, y)], fill=0, width=3)
            fixed += 1
    # 左右边线（检查竖向覆盖率）
    for x in (x0, x1):
        seg = dark[y0:y1 + 1, max(0, x - 2):x + 3]
        cov = seg.any(axis=1).mean() if seg.size else 0
        if cov < 0.9:
            draw.line([(x, y0), (x, y1)], fill=0, width=3)
            fixed += 1
    if fixed:
        im.save(png_path)
    return fixed


def redraw_file(src: Path, dst: Path = None, client=None, model=None, scale: float = 2.0,
                question_text: str = "", reference: Path = None, qa: bool = True) -> Path:
    """一张配图 → 重绘 PNG（带 QA 自检：不过则带反馈重试一次，仍不过抛异常→调用方退回还原图）"""
    src = Path(src)
    if dst is None:
        dst = src.with_name(src.stem + "_重绘.png")
    dst = Path(dst)
    if client is None:
        from llm_provider import make_client, get_model
        client = make_client()
        model = model or get_model(vision=True)

    feedback = ""
    last_err = ""
    for _attempt in range(2):
        try:
            svg = ask_svg(client, model, src, question_text=question_text,
                          reference=reference, feedback=feedback)
            render_svg_to_png(svg, dst, scale=scale)
            try:
                bridge_line_gaps(dst)
                fix_table_border(dst)
            except Exception:
                pass
            ok, why = redraw_quality_ok(dst, src)
            if not ok:
                last_err = why
                feedback = why
                continue
            if qa:
                ok2, issues = qa_redraw(client, model, src, dst, question_text)
                if not ok2:
                    last_err = "自检不合格：" + issues
                    feedback = issues
                    continue
            return dst
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:150]}"
    raise RuntimeError(f"重绘两次仍未通过（{last_err}）")


def _dark_ratio(png_path: Path) -> float:
    """图里「有墨」的像素占比（0~1）：判断重绘是不是空白/丢线"""
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(png_path).convert("L")
        im.thumbnail((400, 400))
        a = np.asarray(im)
        return float((a < 160).mean())
    except Exception:
        return 1.0


def redraw_quality_ok(out: Path, ref: Path) -> tuple:
    """重绘结果自动质检：接近空白 / 线条比原图少一大截 → 不可用（回去用还原图）

    返回 (ok, 说明)
    """
    d_out = _dark_ratio(out)
    if d_out < 0.004:
        return False, f"重绘图几乎空白（墨迹 {d_out:.3%}）"
    # 注意：参考裁剪图可能含题干文字（墨量高），不能按比例要求重绘图“墨量够多”；
    # 只要不是空白/极稀疏就行，内容是否完整交给 QA 自检（qa_redraw）
    if d_out < 0.008:
        return False, f"重绘图线条过少（墨迹 {d_out:.2%}）"
    return True, ""


def revert_to_restored(date: str, substr: str, rebuild: bool = True) -> dict:
    """把配图退回「试卷还原」版（AI 重绘画得不对时用）"""
    import json
    from datetime import datetime

    d = BASE / "02_错题文件" / date / "文档"
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    if not files:
        return {"date": date, "error": "没有 错题数据_*.json"}
    jp = files[-1]
    data = json.loads(jp.read_text(encoding="utf-8"))
    qs = data.get("questions") or []
    n = 0
    for q in qs:
        img = q.get("_diagram_image") or ""
        rst = q.get("_diagram_restored") or ""
        if substr and substr not in img and substr not in rst:
            continue
        if substr or "_重绘" in img:
            if rst and img != rst:
                q["_diagram_image"] = rst
                q["_diagram_note"] = "重绘不合格，已退回还原图"
                n += 1
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if rebuild and n:
        import pipeline as PL
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        PL.write_mistake_docs(qs, d, ts)
    return {"date": date, "reverted": n, "json": jp.name}


def redraw_date(date: str, apply: bool = False, rebuild: bool = True, scale: float = 2.0,
                force: bool = False, only: str = "") -> dict:
    """把某日期错题里的配图全部重绘（存 *_重绘.png，写回 _diagram_redraw）

    apply=True 同时把错题集里用的图换成重绘版（_diagram_restored 留着还原版）。
    并发 3 张一起画（每张要调视觉模型 20~40 秒）。
    """
    import json
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from datetime import datetime

    d = BASE / "02_错题文件" / date / "文档"
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    if not files:
        return {"date": date, "redrawn": 0, "error": "没有 错题数据_*.json"}
    jp = files[-1]
    data = json.loads(jp.read_text(encoding="utf-8"))
    qs = data.get("questions") or []
    from llm_provider import make_client, get_model
    client = make_client()
    model = get_model(vision=True)

    todo = []
    for q in qs:
        rel = q.get("_diagram_image")
        if not rel:
            continue
        src_rel = q.get("_diagram_restored") or rel
        if "_重绘" in src_rel:
            src_rel = src_rel.replace("_重绘", "")
        src = d / src_rel
        if not src.exists():
            continue
        if only and only not in src.name:
            continue
        out = src.with_name(src.stem + "_重绘.png")
        need = force or not out.exists()
        if not need:
            fix_table_border(out)
        todo.append((q, src, out, need))

    def work(item):
        q, src, out, need = item
        try:
            if need:
                full = BASE / "02_错题文件" / date / "截图" / (q.get("_source_image") or "")
                redraw_file(src, out, client=client, model=model, scale=scale,
                            question_text=q.get("question_text") or "",
                            reference=full if full.exists() else None)
            ok, why = redraw_quality_ok(out, src)
            if not ok:
                return q, src, out, False, why
            return q, src, out, True, ""
        except Exception as e:
            return q, src, out, False, f"{type(e).__name__}: {str(e)[:120]}"

    done, failed = 0, 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(work, it) for it in todo]
        for ft in as_completed(futs):
            q, src, out, ok, err = ft.result()
            if not ok:
                failed += 1
                print(f"  ✗ {src.name}: {err}")
                continue
            rel = q.get("_diagram_image")
            if not q.get("_diagram_restored"):
                q["_diagram_restored"] = rel
            q["_diagram_redraw"] = f"插图/{out.name}"
            if apply:
                q["_diagram_image"] = f"插图/{out.name}"
            done += 1
            print(f"  ✓ 重绘 {src.name} → {out.name}")

    jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if rebuild and done:
        import pipeline as PL
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        PL.write_mistake_docs(qs, d, ts)
    return {"date": date, "redrawn": done, "failed": failed, "applied": bool(apply), "json": jp.name}


def switch_back(date: str, rebuild: bool = True) -> dict:
    """把配图从重绘版切回试卷还原版（_diagram_restored）"""
    import json
    from datetime import datetime

    d = BASE / "02_错题文件" / date / "文档"
    files = sorted(d.glob("错题数据_*.json")) if d.is_dir() else []
    if not files:
        return {"date": date, "error": "没有 错题数据_*.json"}
    jp = files[-1]
    data = json.loads(jp.read_text(encoding="utf-8"))
    qs = data.get("questions") or []
    n = 0
    for q in qs:
        if q.get("_diagram_restored"):
            q["_diagram_image"] = q["_diagram_restored"]
            n += 1
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if rebuild and n:
        import pipeline as PL
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        PL.write_mistake_docs(qs, d, ts)
    return {"date": date, "reverted": n}


def main():
    ap = argparse.ArgumentParser(description="AI 重绘配图为 SVG → PNG")
    ap.add_argument("src", nargs="?", default="")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--date", default="", help="按日期批量重绘（读 错题数据_*.json 里的配图）")
    ap.add_argument("--apply", action="store_true", help="把错题集里的配图换成重绘版")
    ap.add_argument("--restore", action="store_true", help="切回试卷还原版（不用重绘）")
    ap.add_argument("--fix", action="store_true", help="只修补已有重绘图的细线缺口/表格边框")
    ap.add_argument("--revert", default="", help="把配图退回还原版（重绘不合格时用；可填文件名片段）")
    ap.add_argument("--force", action="store_true", help="强制重新生成已有重绘图")
    ap.add_argument("--only", default="", help="只处理文件名包含该字串的配图")
    ap.add_argument("--no-rebuild", action="store_true", help="批量时不重建 docx")
    args = ap.parse_args()

    if args.date and args.revert:
        print("✅", revert_to_restored(args.date, args.revert))
        return 0

    if args.date and args.fix:
        from pathlib import Path as _P
        d = BASE / "02_错题文件" / args.date / "文档" / "插图"
        n = 0
        for f in sorted(d.glob("*_重绘.png")):
            n += bridge_line_gaps(f)
            n += fix_table_border(f)
        print(f"✅ 补线缺口/边框 {n} 处")
        return 0

    if args.date and args.restore:
        print("✅", switch_back(args.date, rebuild=not args.no_rebuild))
        return 0

    if args.date:
        r = redraw_date(args.date, apply=args.apply,
                        rebuild=not args.no_rebuild, scale=args.scale,
                        force=args.force, only=args.only)
        print("✅" if not r.get("error") else "❌", r)
        return 0 if not r.get("error") else 1

    if not args.src:
        ap.error("需要 src 或 --date")
    out = redraw_file(Path(args.src), Path(args.out) if args.out else None, scale=args.scale)
    print(f"✅ 已重绘 → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
