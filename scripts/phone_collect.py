# -*- coding: utf-8 -*-
"""
📱 手机拍照收图服务（v2 · 极速版）
======================================
手机打开网页 → 点「拍照」或「相册多选」→ **立刻自动上传**，不用再点上传按钮、
不用等压缩、不用选模式。照片直接落到电脑文件夹。

两种入库模式（都进 `02_错题文件/<日期>/截图/`，后台自动识别）：
  A. 📄 试卷整页  →  02_错题文件/YYYY-MM-DD/截图/手机扫描_时间_序号.jpg
                 （整页图上有红框圈错题 → 只识别红框里的题）
  B. ✂️ 错题截图  →  02_错题文件/YYYY-MM-DD/截图/手机拍摄_时间_序号.jpg
                 （裁好的单题图 → 整张识别 → 直接进当天错题集）

v2 相比 v1 的优化（都是为了「少条件 + 无延迟感」）：
  1. 取本机 IP：PowerShell(7.4s) → ctypes GetAdaptersAddresses(0.014s)
  2. 前端：选完即传（无上传按钮）、每张独立请求并行、逐张进度/✅ 反馈
  3. 前端压缩挪到「需要时才做」，用 OffscreenCanvas.convertToBlob（不卡主线程）
  4. 服务端：存盘即返回，超长边缩图丢后台线程池（原子替换，名字不变）
  5. 关掉 werkzeug 每请求日志 + 访问日志降级为「每个 IP 只记一次」
  6. /api/today 加 1.5s 缓存；页面只请求一次
  7. 批量上传带 batch/seq/total，并行上传也能保持拍照顺序
  8. 端口全被占时，若已有实例在跑就友好退出（看板/开机自启不会互相打架）

用法:
  python scripts/phone_collect.py              # 自动选端口 80 → 8080 → 5000
  python scripts/phone_collect.py --port 8080
  python scripts/phone_collect.py --quiet      # 不打印（pythonw 后台常驻用）
"""

import io
import os
import re
import sys
import json
import time
import socket
import logging
import argparse
import threading
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

# pythonw 启动时无控制台，sys.stdout/stderr 为 None，补占位避免崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Windows 控制台默认 GBK，emoji/中文会抛 UnicodeEncodeError，强制 UTF-8
try:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from flask import Flask, request, jsonify, render_template_string, send_from_directory, abort

# ===== 路径配置 =====
BASE = Path(__file__).resolve().parent.parent
RAW_DIR = BASE / "01_原始素材"
MISTAKE_DIR = BASE / "02_错题文件"
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}
MAX_TOTAL_BYTES = 500 * 1024 * 1024      # 单次请求上限（手机端一张一个请求）
MAX_DIM = 2200                           # 长边上限（Tesseract / 视觉模型都用不到更大）
JPEG_QUALITY = 86

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_TOTAL_BYTES
app.config["JSON_AS_ASCII"] = False

ICON_CACHE = BASE / "_phone_icons"
STATE_FILE = BASE / "_phone_collect_state.json"
ACCESS_LOG = BASE / "_phone_collect_access.log"

# 每请求日志在 Windows 控制台下很慢，只留错误
logging.getLogger("werkzeug").setLevel(logging.ERROR)

QUIET = False
ACCESS_KEY = ""      # --access-key：经公网隧道进来的请求要带 ?k=口令（局域网直连不拦）


def _log(*args):
    """打印（--quiet / pythonw 无控制台时静默）"""
    if QUIET:
        return
    try:
        if sys.stdout is None:
            return
        print(*args)
    except Exception:
        pass


# ===== 访问记录（降级：每个 IP 每个进程只写一行）=====

_SEEN_IPS: set = set()


def _via_tunnel() -> bool:
    """这个请求是不是经公网隧道（cloudflared）进来的"""
    return bool(request.headers.get("Cf-Connecting-Ip")
                or request.headers.get("Cf-Ray")
                or request.headers.get("X-Forwarded-For"))


@app.before_request
def _check_access_key():
    """公网隧道入口要口令；本机/局域网直连不受影响"""
    if not ACCESS_KEY or not _via_tunnel():
        return None
    k = request.args.get("k") or request.cookies.get("pck") or ""
    if k == ACCESS_KEY:
        request.environ["_pck_ok"] = True
        return None
    return (
        "<meta charset='utf-8'><body style='font-family:sans-serif;padding:24px;line-height:1.7'>"
        "<h3>需要访问口令</h3>请扫描电脑上「公网隧道」窗口里的二维码，<br>"
        "或在网址后面加上 <code>?k=口令</code>。"
        "</body>", 403,
    )


@app.before_request
def _log_access():
    try:
        ip = request.remote_addr or "?"
        if ip.startswith("127.") or ip in _SEEN_IPS:
            return None
        _SEEN_IPS.add(ip)
        line = (f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  "
                f"{ip:<16} connected\n")
        with open(ACCESS_LOG, "a", encoding="utf-8") as fp:
            fp.write(line)
    except OSError:
        pass
    return None


@app.after_request
def _cache_headers(resp):
    """接口不缓存（避免手机拿到旧页面），图标长缓存；隧道口令记住 30 天"""
    p = request.path
    if p.startswith("/icon-"):
        resp.headers["Cache-Control"] = "public, max-age=2592000"
    elif p.startswith("/api/") or p in ("/", "/upload", "/ping", "/manifest.webmanifest"):
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
    if ACCESS_KEY and request.environ.get("_pck_ok") and not request.cookies.get("pck"):
        try:
            resp.set_cookie("pck", ACCESS_KEY, max_age=86400 * 30, samesite="Lax")
        except Exception:
            pass
    return resp


# ===== 目录 / 命名 =====

def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def target_dir(mode: str) -> Path:
    """按模式返回今天的入库目录（两种模式都落 02_错题文件/<日期>/截图/）"""
    d = today()
    p = MISTAKE_DIR / d / "截图"
    p.mkdir(parents=True, exist_ok=True)
    return p


def prefix_for(mode: str) -> str:
    # 手机传的图统一前缀（后台按图片特征自动判断 截图 / 红框整页）
    return "手机拍摄"


# ===== 错题截图 → 自动进错题集（quick_mistakes 懒加载）=====

_QUICK = {"mod": None, "err": ""}


def _quick_mod():
    """按需 import quick_mistakes，不拖慢收图服务启动"""
    if _QUICK["mod"] is None and not _QUICK["err"]:
        try:
            import quick_mistakes as QM
            _QUICK["mod"] = QM
        except Exception as e:          # 缺依赖/语法错都不该影响收图
            _QUICK["err"] = f"{type(e).__name__}: {e}"
    return _QUICK["mod"]


def _quick_boot(day=None):
    """启动「错题截图直入错题集」后台 worker（幂等）+ 立刻扫一次

    day 不是今天时（跨零点上传）要把那一天登记上，否则 worker 只扫今天会漏掉。
    """
    try:
        m = _quick_mod()
        if m is None:
            return
        if day and day != today():
            m.request_dates([day])
        m.start_worker()
        m.kick()
    except Exception:
        pass


def safe_ext(filename: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    return ext if ext in ALLOWED_EXT else ".jpg"


def _scan_max_index(folder: Path, prefix: str) -> int:
    """目录里同前缀文件的最大序号（只看文件名，不读文件）"""
    mx = 0
    try:
        for f in folder.iterdir():
            if not f.is_file() or not f.name.startswith(prefix + "_"):
                continue
            m = re.search(r"_(\d+)$", f.stem)
            mx = max(mx, int(m.group(1)) if m else 1)
    except OSError:
        pass
    return mx


_NAME_LOCK = threading.Lock()
_BATCH: dict = {}        # batch_id -> {folder, prefix, ts, base, total, at}
_RESERVED: dict = {}     # (folder, prefix) -> 已预留到的序号


def _alloc_name(folder: Path, prefix: str, ext: str,
                batch: str = "", seq=None, total: int = 0):
    """分配文件名。带 batch/seq/total 时按「批次基址 + 顺序号」命名，
    这样并行上传也能保证落盘顺序 = 手机上的拍照顺序。"""
    with _NAME_LOCK:
        key = (str(folder), prefix)
        now = time.time()

        # 清理 30 分钟前的批次记录
        if len(_BATCH) > 64:
            for k in [k for k, v in _BATCH.items() if now - v["at"] > 1800]:
                _BATCH.pop(k, None)

        if batch and seq is not None and total > 0:
            rec = _BATCH.get(batch)
            if rec is None or rec["folder"] != str(folder) or rec["prefix"] != prefix:
                base = max(_scan_max_index(folder, prefix),
                           _RESERVED.get(key, 0)) + 1
                rec = {
                    "folder": str(folder), "prefix": prefix,
                    "ts": datetime.now().strftime("%Y%m%d_%H%M%S"),
                    "base": base, "total": int(total), "at": now,
                }
                _BATCH[batch] = rec
                _RESERVED[key] = base + int(total) - 1
            idx = rec["base"] + int(seq)
            # 注：序号固定 2 位（与历史文件保持一致）。单日进图超过 99 张时
            # 字典序会错位，属于旧格式的固有约束，改了会让新老文件排序更乱。
            name = f"{prefix}_{rec['ts']}_{idx:02d}{ext}"
            names = rec.setdefault("names", set())
            # 同名文件可能是：① 同批次重试（要覆盖）② 另一个进程（局域网/隧道两个实例）占了
            guard = 0
            while (folder / name).exists() and name not in names and guard < 60:
                idx += 1
                guard += 1
                _RESERVED[key] = max(_RESERVED.get(key, 0), idx)
                name = f"{prefix}_{rec['ts']}_{idx:02d}{ext}"
            names.add(name)
            return name, rec["ts"]

        # 老式顺序命名（兼容旧页面 / 单张调用）
        idx = max(_scan_max_index(folder, prefix), _RESERVED.get(key, 0)) + 1
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"{prefix}_{ts}_{idx:02d}{ext}"
        guard = 0
        while (folder / name).exists() and guard < 60:      # 跳扫已存在的（霘又/多实例）
            idx += 1
            guard += 1
            name = f"{prefix}_{ts}_{idx:02d}{ext}"
        _RESERVED[key] = idx
        return name, ts


# ===== 图片归一化（后台线程池）=====

def _image_size_fast(path: Path):
    """只读图片头部拿 (w, h)——不加载像素，~1ms"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def _resize_to(src: Path, dst: Path, new_size=None):
    """重编码成 JPEG（必要时缩放）。dst 后缀可能是 .part，所以格式写死"""
    from PIL import Image
    with Image.open(src) as im:
        if new_size:
            im = im.resize(new_size, Image.LANCZOS)
        im.convert("RGB").save(dst, "JPEG", quality=JPEG_QUALITY)


def _shrink_in_place(path: Path) -> None:
    """长边超过 MAX_DIM 就缩图，写临时文件后原子替换（名字不变）

    临时文件必须：①不带图片后缀、②不带「手机扫描_」前缀，否则在缩图那几十 ms 里
    会被 pipeline / auto_rename / /api/today 当成另一张正常的图处理。
    """
    tmp = None
    try:
        size = _image_size_fast(path)
        if not size:
            return
        w, h = size
        longest = max(w, h)
        if longest <= MAX_DIM:
            return
        scale = MAX_DIM / longest
        new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
        tmp = path.with_name("_tmp_" + path.stem + ".part")
        _resize_to(path, tmp, new_size)
        if not path.exists():
            # 缩图期间可能被重命名/移动了 —— 别把旧名“活”过来
            tmp.unlink()
            return
        os.replace(tmp, path)
    except Exception:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


_NORM_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="norm")


def _enqueue_shrink(path: Path) -> None:
    try:
        _NORM_POOL.submit(_shrink_in_place, path)
    except RuntimeError:
        _shrink_in_place(path)


def normalize_image(path: Path) -> tuple:
    """同步归一化（只有 HEIC/HIF 才走这里；普通 JPEG 存盘即可用）"""
    ext = path.suffix.lower()
    is_heic = ext in (".heic", ".heif")

    try:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        from PIL import Image

        with Image.open(path) as im:
            im.load()
            w, h = im.size
            longest = max(w, h)
            need_resize = longest > MAX_DIM

            if not is_heic and not need_resize:
                return path, ""

            if need_resize:
                scale = MAX_DIM / longest
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)

            out = path.with_suffix(".jpg")
            im.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)

        if out != path and path.exists():
            path.unlink()
        return out, ""
    except Exception as e:
        if is_heic:
            return path, f"{path.name} 无法转换({type(e).__name__})，重命名时可能读不了"
        return path, ""


# ===== 图标（带磁盘缓存）=====

def make_icon(size: int) -> Path:
    """画一个图标返回路径（绿渐变底 + 白色相机），带磁盘缓存"""
    cache = ICON_CACHE / f"icon-{size}.png"
    if cache.exists():
        return cache
    ICON_CACHE.mkdir(parents=True, exist_ok=True)

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (size, size), (15, 17, 21))
    d = ImageDraw.Draw(img)

    for y in range(size):
        t = y / max(1, size - 1)
        r = int(34 + (22 - 34) * t)
        g = int(197 + (160 - 197) * t)
        b = int(94 + (80 - 94) * t)
        d.line([(0, y), (size, y)], fill=(r, g, b))

    white = (255, 255, 255)
    dark = (18, 54, 34)

    body = [0.17 * size, 0.32 * size, 0.83 * size, 0.77 * size]
    d.rounded_rectangle(body, radius=int(size * 0.07), fill=white)

    bump = [0.37 * size, 0.23 * size, 0.63 * size, 0.36 * size]
    d.rounded_rectangle(bump, radius=int(size * 0.035), fill=white)

    cx, cy = 0.5 * size, 0.555 * size
    r_out = 0.155 * size
    d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=dark)
    r_in = 0.095 * size
    d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=white)
    r_core = 0.042 * size
    d.ellipse([cx - r_core, cy - r_core, cx + r_core, cy + r_core], fill=dark)

    r_lamp = 0.028 * size
    lx, ly = 0.735 * size, 0.395 * size
    d.ellipse([lx - r_lamp, ly - r_lamp, lx + r_lamp, ly + r_lamp], fill=dark)

    img.save(cache, "PNG")
    return cache


# ===== 前端页面 =====
PAGE = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="收图">
<meta name="theme-color" content="#0e1014">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icon-180.png">
<link rel="icon" type="image/png" href="/icon-192.png">
<title>收图</title>
<script>
/* 主题：06:00–18:00 浅色 / 其余深色；右上角按钮可手动覆盖 */
(function () {
  try {
    var m = localStorage.getItem('pc_theme') || 'auto';
    var h = new Date().getHours();
    var t = (m === 'light' || m === 'dark') ? m : ((h >= 6 && h < 18) ? 'light' : 'dark');
    document.documentElement.dataset.theme = t;
  } catch (e) { document.documentElement.dataset.theme = 'dark'; }
})();
</script>
<style>
:root{
  --page:#0e1014; --card:#151821; --card2:#171b24; --line:#232833; --line2:#20252f;
  --txt:#e9edf3; --txt2:#c3cbd8; --mut:#8b94a3; --dim:#8791a0; --dim2:#7f8a9a;
  --accent-txt:#8ef0bd; --seg-on:#1f2632; --hover:#1b2129;
  --red-bg:#2a1416; --red-border:#4a2027; --red-txt:#fca5a5; --red-txt2:#fecaca; --red-border2:#5a2229;
  --toast-bg:#16281f; --toast-border:#1f5b37; --toast-txt:#7ee2a4;
  --dot-off:#3a4150; --input-line:#262c39;
}
html[data-theme="light"]{
  --page:#f2f5f9; --card:#ffffff; --card2:#f4f7fb; --line:#dbe1ea; --line2:#e6ebf2;
  --txt:#18202c; --txt2:#2c3646; --mut:#556274; --dim:#5f6b7e; --dim2:#5f6b7e;
  --accent-txt:#0b6437; --seg-on:#e2f2ea; --hover:#eef2f7;
  --red-bg:#fdeaea; --red-border:#efb4ae; --red-txt:#b3261e; --red-txt2:#8f1d17; --red-border2:#efb4ae;
  --toast-bg:#e6f7ee; --toast-border:#8fcca9; --toast-txt:#0b6437;
  --dot-off:#c3ccd9; --input-line:#d5dbe5;
}
html[data-theme="light"] body{background:var(--page)}
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{background:var(--page)}
body{font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','HarmonyOS Sans SC','Microsoft YaHei',sans-serif;
     color:var(--txt);padding:calc(env(safe-area-inset-top) + 12px) 14px calc(env(safe-area-inset-bottom) + 24px);
     max-width:560px;margin:0 auto}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}
header h1{font-size:20px;font-weight:700;letter-spacing:.4px}
header h1 em{font-style:normal;background:linear-gradient(135deg,#4ade80,#22d3ee);
  -webkit-background-clip:text;-webkit-text-fill-color:transparent}
.link{display:flex;align-items:center;gap:6px;font-size:11.5px;color:var(--mut)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--dot-off);transition:.25s}
.dot.ok{background:#34d399;box-shadow:0 0 0 4px rgba(52,211,153,.15)}
.dot.bad{background:var(--red-txt);box-shadow:0 0 0 4px rgba(248,113,113,.15)}

.seg{display:flex;background:var(--card);border:1px solid var(--line);border-radius:12px;
     padding:3px;margin-bottom:12px}
.seg button{flex:1;padding:9px 0;border:none;background:none;color:var(--mut);font-size:13px;
     font-weight:600;border-radius:9px;cursor:pointer;transition:.18s;font-family:inherit}
.seg button.on{background:var(--seg-on);color:var(--accent-txt)}
.hint{font-size:11.5px;color:var(--dim);margin:-6px 0 12px 3px;line-height:1.5}

.act{display:flex;align-items:center;gap:14px;width:100%;padding:18px 20px;border-radius:16px;
     border:none;cursor:pointer;font-family:inherit;text-align:left;transition:transform .12s,filter .12s}
.act:active{transform:scale(.985);filter:brightness(1.08)}
.act .ico{font-size:30px;line-height:1}
.act .t{font-size:18px;font-weight:800;letter-spacing:.3px}
.act .s{font-size:11.5px;opacity:.62;margin-top:3px;font-weight:500}
.act.cam{background:linear-gradient(135deg,#34d399,#0ea5e9);color:#03130c;margin-bottom:10px}
.act.pick{background:var(--card2);color:var(--txt2);border:1px solid var(--input-line)}
.act.pick .s{opacity:.5}
.act input{display:none}

.banner{margin-top:12px;padding:11px 13px;border-radius:12px;font-size:12.5px;line-height:1.65;
        background:var(--red-bg);color:var(--red-txt);border:1px solid var(--red-border);display:none}
.banner.on{display:block}
.banner a,.banner button{color:var(--red-txt2);background:none;border:none;font:inherit;text-decoration:underline;
        cursor:pointer;padding:0}

.queue{margin-top:16px;display:flex;flex-direction:column;gap:8px}
.item{display:flex;align-items:center;gap:11px;background:var(--card);border:1px solid var(--line2);
      border-radius:13px;padding:9px;animation:in .18s ease-out}
@keyframes in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.item img{width:46px;height:56px;object-fit:cover;border-radius:8px;background:var(--page);flex:none}
.item .meta{flex:1;min-width:0}
.item .nm{font-size:12px;color:var(--txt2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.item .st{font-size:11px;color:var(--mut);margin-top:3px}
.item .st.ok{color:var(--accent-txt)}
.item .st.err{color:var(--red-txt)}
.item .ico2{font-size:18px;flex:none;width:22px;text-align:center}
.bar{height:3px;border-radius:3px;background:var(--line);margin-top:6px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#4ade80,#22d3ee);
       transition:width .12s linear}

.foot{margin-top:18px;border-top:1px solid #1c2029;padding-top:12px}
.stat{display:flex;justify-content:space-between;font-size:12.5px;color:var(--mut)}
.stat b{color:var(--txt2);font-weight:600}
details{margin-top:12px;font-size:12.5px;color:var(--mut)}
summary{cursor:pointer;color:var(--dim2);padding:6px 0;list-style:none}
summary::-webkit-details-marker{display:none}
summary::before{content:'▸ ';color:var(--dim)}
details[open] summary::before{content:'▾ '}
details p,details li{line-height:1.75;color:var(--mut)}
details b{color:var(--txt2)}
details ul{padding-left:16px;margin-top:4px}
.ghost{width:100%;margin-top:10px;padding:11px;border-radius:11px;border:1px solid var(--input-line);
       background:var(--card);color:var(--mut);font-size:12.5px;cursor:pointer;font-family:inherit}
.ghost:active{background:var(--hover)}
#toast{position:fixed;left:50%;bottom:calc(env(safe-area-inset-bottom) + 26px);transform:translate(-50%,14px);
       background:var(--toast-bg);border:1px solid var(--toast-border);color:var(--toast-txt);font-size:13px;font-weight:600;
       padding:11px 18px;border-radius:999px;opacity:0;transition:.22s;pointer-events:none;z-index:9}
#toast.on{opacity:1;transform:translate(-50%,0)}
#toast.bad{background:var(--red-bg);border-color:var(--red-border2);color:var(--red-txt)}
</style>
</head>
<body>
<header>
  <h1><em>上传</em></h1>
  <div style="display:flex;align-items:center;gap:10px">
    <div class="link"><span id="linkTxt">连接中…</span><span class="dot" id="linkDot"></span></div>
    <button id="themeBtn" onclick="toggleTheme()" title="主题"
      style="background:var(--card);border:1px solid var(--line);color:var(--txt);border-radius:10px;
             width:38px;height:38px;font-size:16px;line-height:1;cursor:pointer">🌙</button>
  </div>
</header>

<div class="hint">错题截图、或红笔圈出错题的整页图都行（可多选），传完自动识别</div>

<button class="act cam" id="btnCam">
  <span class="ico">📷</span>
  <span><span class="t">拍照上传</span><span class="s">拍完立刻自动传到电脑</span></span>
  <input type="file" id="inCam" accept="image/*" capture="environment">
</button>

<button class="act pick" id="btnPick">
  <span class="ico">🖼️</span>
  <span><span class="t">从相册选</span><span class="s">可多选，选完立刻自动传</span></span>
  <input type="file" id="inPick" accept="image/*" multiple>
</button>

<div class="banner" id="banner"></div>

<div class="queue" id="queue"></div>

<div class="foot">
  <div class="stat"><span id="cnt">今天 —</span><span id="last"></span></div>
  <details>
    <summary>拍前须知 · 添加到桌面 · 连接自检</summary>
    <p style="margin-top:8px">
      <b>红色标记</b>：用相册编辑的红色画笔把错题圈出来（或打叉），
      AI 靠红色判定哪道是错题，没标记的当正确。<br>
      <b>一张图 = 一页试卷</b>，不用裁成多张，直接传原图最快。
    </p>
    <p style="margin-top:8px">
      <b>添加到桌面</b>：浏览器菜单 →「添加到主屏幕 / 添加到桌面」，
      以后点图标全屏打开，不用再扫码。
    </p>
    <p style="margin-top:8px">
      <b>电脑端</b>：保持「手机收图」在跑（或装了开机自启就永远在），手机用系统浏览器打开。
    </p>
    <button class="ghost" id="btnPing">📡 连接自检</button>
  </details>
</div>

<div id="toast"></div>

<script>
'use strict';
/* ---------- 主题：按时间自动切（06:00–18:00 浅色 / 其余深色），可手动覆盖 ---------- */
const THEME_KEY = 'pc_theme';
const THEME_MODES = ['auto', 'light', 'dark'];
function themeMode() { try { return localStorage.getItem(THEME_KEY) || 'auto'; } catch (e) { return 'auto'; } }
function themeByTime() { const h = new Date().getHours(); return (h >= 6 && h < 18) ? 'light' : 'dark'; }
function applyTheme() {
  const m = themeMode();
  const t = (m === 'light' || m === 'dark') ? m : themeByTime();
  document.documentElement.dataset.theme = t;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', t === 'light' ? '#f2f5f9' : '#0e1014');
  const btn = document.getElementById('themeBtn');
  if (btn) {
    btn.textContent = t === 'light' ? '☀️' : '🌙';
    btn.title = '主题：' + (m === 'auto' ? '自动按时间' : (m === 'light' ? '浅色' : '深色'));
  }
}
function toggleTheme() {
  const cur = themeMode();
  const next = THEME_MODES[(THEME_MODES.indexOf(cur) + 1) % THEME_MODES.length];
  try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
  applyTheme();
  if (typeof toast === 'function') {
    toast(next === 'auto' ? '主题：自动按时间' : (next === 'light' ? '主题：浅色' : '主题：深色'));
  }
}
applyTheme();
setInterval(applyTheme, 60000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) applyTheme(); });

const $ = s => document.querySelector(s);
const MAX_DIM = 2400, QUALITY = 0.85, FAST_BYTES = 2.5 * 1024 * 1024;

const state = {
  mode: localStorage.getItem('pc_mode') === 'snap' ? 'snap' : 'page',
  items: [],
  lastPing: null,
};
try { state.lastPing = JSON.parse(localStorage.getItem('pc_ping') || 'null'); } catch (e) {}

/* ---------- 模式（固定：自动判断，不再让用户选） ---------- */
state.mode = 'snap';

/* ---------- 选择文件 ---------- */
$('#btnCam').addEventListener('click', () => $('#inCam').click());
$('#btnPick').addEventListener('click', () => $('#inPick').click());
$('#inCam').addEventListener('change', onPick);
$('#inPick').addEventListener('change', onPick);

function onPick(e) {
  const files = Array.from(e.target.files || []);
  e.target.value = '';                       // 允许连续拍同一张
  if (!files.length) return;
  addFiles(files);
}

function addFiles(files) {
  const batch = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const total = files.length;
  files.forEach((file, seq) => {
    const item = {
      id: ++uid, file, batch, seq, total,
      name: file.name || 'photo.jpg',
      mode0: state.mode,
      status: 'wait', progress: 0, ms: 0, err: '', note: '', nums: [], title: '',
      thumb: URL.createObjectURL(file),
    };
    state.items.push(item);
    makeCard(item);
    pump(item);                              // 立刻开始，不等其它张
  });
  buzz(10);
  trimQueue();
}
let uid = 0;

const sleep = ms => new Promise(r => setTimeout(r, ms));

/* ---------- 单张流水线：必要时本地缩图 → 上传 → 等识别入库 ---------- */
async function pump(item) {
  try {
    item.status = 'opt'; paint(item);
    const blob = await shrink(item.file);
    item.status = 'up'; paint(item);
    const d = await uploadOne(blob, item);
    item.name = d.name || (d.saved && d.saved[0]) || item.name;
    item.ms = d.ms || 0;
    item.date = d.date || '';

    // 两种模式都自动识别（红框整页 → 逐框；截图 → 整张）
    item.status = 'ai'; paint(item);
    buzz(18);
    const how = await waitQuick(item);
    if (how === 'failed') throw new Error(item.err || '识别失败');
    if (how === 'pending') item.note = '已上传 · 识别排队中';
    else if (!item.nums || !item.nums.length) item.note = '已识别 · 与已有错题重复';

    item.status = 'ok';
    paint(item);
    if (item.nums && item.nums.length) {
      toast(`已进错题集（第 ${item.nums.join('、')} 题）✓`);
    } else if (item.status === 'ok') {
      toast(item.note || '已入库 ✓');
    }
    buzz(18);
    refreshToday(true);
  } catch (err) {
    item.status = 'err';
    item.err = (err && err.message) || '上传失败';
    paint(item);
    toast(item.err, true);
  }
}

/* 轮询：这张截图识别成错题了没 */
async function waitQuick(item, tries = 150) {
  const q = '?names=' + encodeURIComponent(item.name) + (item.date ? '&date=' + item.date : '');
  for (let i = 0; i < tries; i++) {
    await sleep(1200);
    try {
      const r = await fetch('/api/quick/status' + q, { cache: 'no-store' });
      const d = await r.json();
      const e = (d.items || {})[item.name] || {};
      if (e.state === 'done') { item.nums = e.nums || []; item.title = e.title || ''; return 'done'; }
      if (e.state === 'failed') { item.err = '识别失败：' + (e.error || '未知原因'); return 'failed'; }
    } catch (err) { /* 网络抖一下就继续轮询 */ }
  }
  return 'pending';
}

/* 本地缩图：只在「文件大 / HEIC」时才做，且用 OffscreenCanvas（不卡主线程） */
async function shrink(file) {
  const type = file.type || '';
  const heic = /hei[cf]/i.test(type) || /\.hei[cf]$/i.test(file.name || '');
  if (type === 'image/gif') return file;
  if (!heic && file.size <= FAST_BYTES) return file;     // 小图直接传，零处理
  try {
    const bmp = await createImageBitmap(file);
    const longest = Math.max(bmp.width, bmp.height);
    const scale = Math.min(1, MAX_DIM / longest);
    if (!heic && scale === 1) { closeBmp(bmp); return file; }
    const w = Math.max(1, Math.round(bmp.width * scale));
    const h = Math.max(1, Math.round(bmp.height * scale));
    let blob = null;
    if (typeof OffscreenCanvas !== 'undefined') {
      const cv = new OffscreenCanvas(w, h);
      cv.getContext('2d').drawImage(bmp, 0, 0, w, h);
      blob = await cv.convertToBlob({ type: 'image/jpeg', quality: QUALITY });
    } else {
      const cv = document.createElement('canvas');
      cv.width = w; cv.height = h;
      cv.getContext('2d').drawImage(bmp, 0, 0, w, h);
      blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', QUALITY));
    }
    closeBmp(bmp);
    if (!blob) return file;
    if (blob.size >= file.size && !heic) return file;
    const base = (file.name || 'photo').replace(/\.[^.]+$/, '');
    return new File([blob], base + '.jpg', { type: 'image/jpeg' });
  } catch (e) {
    return file;                              // 解不了（HEIC 等）→ 原样传，服务端处理
  }
}
function closeBmp(b) { try { b && b.close && b.close(); } catch (e) {} }

/* 上传单张：XHR 才能拿到实时进度 */
function uploadOne(blob, item) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append('photos', blob, blob.name || (item.name || 'photo.jpg'));
    fd.append('mode', state.mode);
    fd.append('batch', item.batch);
    fd.append('seq', String(item.seq));
    fd.append('total', String(item.total));

    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/upload', true);
    xhr.timeout = 90000;
    xhr.upload.onprogress = e => {
      if (!e.lengthComputable) return;
      item.progress = Math.min(1, e.loaded / e.total);
      paint(item);
    };
    xhr.onload = () => {
      let d = null;
      try { d = JSON.parse(xhr.responseText); } catch (e) {}
      if (xhr.status >= 200 && xhr.status < 300 && d && d.ok) resolve(d);
      else reject(new Error((d && d.error) || ('HTTP ' + xhr.status)));
    };
    xhr.onerror = () => reject(new Error('网络断了，点这张重试'));
    xhr.ontimeout = () => reject(new Error('超时，点这张重试'));
    xhr.send(fd);
  });
}

/* ---------- 队列卡片 ---------- */
const queueEl = $('#queue');
function makeCard(item) {
  const el = document.createElement('div');
  el.className = 'item';
  const img = document.createElement('img');
  img.src = item.thumb;
  img.alt = '';
  const meta = document.createElement('div');
  meta.className = 'meta';
  const nm = document.createElement('div'); nm.className = 'nm'; nm.textContent = item.name;
  const st = document.createElement('div'); st.className = 'st';
  const bar = document.createElement('div'); bar.className = 'bar';
  const barI = document.createElement('i');
  bar.appendChild(barI);
  meta.appendChild(nm); meta.appendChild(st); meta.appendChild(bar);
  const ico = document.createElement('div'); ico.className = 'ico2';
  el.appendChild(img); el.appendChild(meta); el.appendChild(ico);
  el.addEventListener('click', () => { if (item.status === 'err') { item.nums = []; item.note = ''; item.err = ''; item.status = 'opt'; pump(item); } });
  queueEl.appendChild(el);
  item.el = { root: el, nm, st, bar, barI, ico };
  paint(item);
}

function paint(item) {
  const e = item.el;
  if (!e) return;
  const pct = Math.round((item.progress || 0) * 100);
  if (item.status === 'opt') {
    e.st.textContent = '优化中…'; e.st.className = 'st';
    e.bar.style.visibility = 'hidden'; e.ico.textContent = '⚙️';
  } else if (item.status === 'up') {
    e.st.textContent = pct > 0 && pct < 100 ? '上传中 ' + pct + '%' : '上传中…';
    e.st.className = 'st';
    e.bar.style.visibility = 'visible'; e.barI.style.width = Math.max(6, pct) + '%';
    e.ico.textContent = '';
  } else if (item.status === 'ai') {
    e.st.textContent = '🧠 识别中，正在整理进错题集…';
    e.st.className = 'st';
    e.bar.style.visibility = 'hidden'; e.ico.textContent = '🧠';
  } else if (item.status === 'ok') {
    if (item.nums && item.nums.length) {
      e.st.textContent = '✅ 已进错题集 · 第 ' + item.nums.join('、') + ' 题';
      e.nm.textContent = (item.title || item.name).slice(0, 46);
    } else if (item.note) {
      e.st.textContent = item.note;
    } else {
      e.st.textContent = '已入库' + (item.ms ? ' · ' + item.ms + 'ms' : '');
    }
    e.st.className = 'st ok';
    e.bar.style.visibility = 'hidden'; e.ico.textContent = '✅';
  } else if (item.status === 'err') {
    e.st.textContent = item.err + '（点我重试）';
    e.st.className = 'st err';
    e.bar.style.visibility = 'hidden'; e.ico.textContent = '↻';
  } else {
    e.st.textContent = '排队中…'; e.ico.textContent = '·';
  }
}

function trimQueue() {
  if (state.items.length <= 14) return;
  const done = state.items.filter(i => i.status === 'ok' || i.status === 'err');
  while (state.items.length > 14 && done.length) {
    const it = done.shift();
    state.items.splice(state.items.indexOf(it), 1);
    if (it.el) it.el.root.remove();
    try { URL.revokeObjectURL(it.thumb); } catch (e) {}
  }
}

/* ---------- 提示 ---------- */
let toastTimer = null;
function toast(text, bad) {
  const el = $('#toast');
  el.textContent = text;
  el.className = 'on' + (bad ? ' bad' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = bad ? 'bad' : ''; }, 1600);
}
function buzz(ms) { try { navigator.vibrate && navigator.vibrate(ms); } catch (e) {} }

/* ---------- 连接状态 / 自检 ---------- */
async function ping(manual) {
  const t0 = performance.now();
  try {
    const r = await fetch('/ping?_=' + Date.now(), { cache: 'no-store' });
    const d = await r.json();
    const ms = Math.round(performance.now() - t0);
    $('#linkDot').className = 'dot ok';
    $('#linkTxt').textContent = '已连电脑 · ' + ms + 'ms';
    $('#banner').className = 'banner';
    d.ms = ms;
    state.lastPing = d;
    try { localStorage.setItem('pc_ping', JSON.stringify(d)); } catch (e) {}
    if (manual) toast('链路正常 ' + ms + 'ms');
  } catch (e) {
    $('#linkDot').className = 'dot bad';
    $('#linkTxt').textContent = '连不上电脑';
    showOffline(manual);
  }
}

function showOffline(manual) {
  const b = $('#banner');
  const alts = (state.lastPing && state.lastPing.urls) || [];
  let html = '连不上电脑：<b>确认手机和电脑在同一个 WiFi</b>，电脑端「手机收图」在运行。<br>' +
             '· 鸿蒙/华为：关掉「WLAN 与移动数据自动切换」<br>' +
             '· 别在微信里打开，用系统浏览器';
  if (alts.length > 1) {
    html += '<br>· 换个地址试试：' + alts.map(u =>
      `<button onclick="location.href='${u}/'">${u.replace(/^https?:\/\//, '')}</button>`).join(' ');
  }
  b.innerHTML = html;
  b.className = 'banner on';
  if (manual) toast('连不上电脑', true);
}
$('#btnPing').addEventListener('click', () => ping(true));

/* ---------- 今日统计 ---------- */
let todayTimer = null;
async function refreshToday(soon) {
  clearTimeout(todayTimer);
  todayTimer = setTimeout(_loadToday, soon ? 400 : 0);
}
async function _loadToday() {
  try {
    const r = await fetch('/api/today?_=' + Date.now(), { cache: 'no-store' });
    const d = await r.json();
    $('#cnt').innerHTML = `今天已上传 <b>${d.total || 0}</b> 张`;
    $('#last').textContent = (d.recent && d.recent[0]) ? '最近：' + d.recent[0] : '';
  } catch (e) {
    $('#cnt').textContent = '今天 —';
  }
}

/* ---------- 生命周期 ---------- */
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') { ping(false); refreshToday(); }
});
window.addEventListener('online', () => ping(false));
window.addEventListener('beforeunload', e => {
  if (state.items.some(i => i.status === 'up' || i.status === 'opt' || i.status === 'wait')) {
    e.preventDefault(); e.returnValue = '';
  }
});

ping(false);
refreshToday();
</script>
</body>
</html>
"""


# ===== 路由 =====

@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/upload", methods=["POST"])
def upload():
    t_start = time.perf_counter()
    mode = request.form.get("mode", "page")
    if mode not in ("page", "snap"):
        mode = "page"

    batch = (request.form.get("batch") or "").strip()[:48]
    seq = request.form.get("seq", type=int)
    total = request.form.get("total", type=int) or 0

    photos = request.files.getlist("photos")
    if not photos:
        return jsonify({"ok": False, "error": "没有收到图片"}), 400

    folder = target_dir(mode)
    prefix = prefix_for(mode)
    saved = []
    warnings = []

    for i, f in enumerate(photos):
        if not f or not f.filename:
            continue
        ext = safe_ext(f.filename)
        # 一次请求多张（老页面）时，seq 递增
        this_seq = (seq + i) if (seq is not None) else None
        name, _ts = _alloc_name(folder, prefix, ext, batch, this_seq, total or len(photos))
        dest = folder / name
        f.save(str(dest))

        # 空文件/坏文件直接丢掉，别把 0 字节垃圾留在素材目录
        try:
            if dest.stat().st_size == 0:
                dest.unlink()
                warnings.append(f"{name} 是空文件，已忽略")
                continue
        except OSError:
            pass

        if ext in (".heic", ".heif"):
            # HEIC 必须同步转码（浏览器/OCR 都读不了），且文件名会变成 .jpg
            final_path, warn = normalize_image(dest)
            if warn:
                warnings.append(warn)
        else:
            final_path, warn = dest, ""
            _enqueue_shrink(dest)      # 存盘即返回，缩图在后台做
            if warn:
                warnings.append(warn)
        saved.append(final_path.name)

    if not saved:
        msg = "；".join(warnings) if warnings else "没有有效图片"
        return jsonify({"ok": False, "error": msg}), 400

    # 两种图都交给后台 worker 识别（红框整页 → 逐框裁剪；截图 → 整张识别）
    day = folder.parent.name if folder.name == "截图" else today()
    threading.Thread(target=_quick_boot, args=(day,), daemon=True).start()

    return jsonify({
        "ok": True,
        "saved": saved,
        "name": saved[0],
        "warnings": warnings,
        "folder": str(folder),
        "count": len(saved),
        "mode": mode,
        "date": day,
        "ms": int((time.perf_counter() - t_start) * 1000),
    })


_TODAY_CACHE = {"ts": 0.0, "data": None}
_TODAY_LOCK = threading.Lock()


def _today_payload() -> dict:
    now = time.time()
    with _TODAY_LOCK:
        d = _TODAY_CACHE["data"]
        if d is not None and now - _TODAY_CACHE["ts"] < 1.5:
            return d

    day = today()
    snap_dir = MISTAKE_DIR / day / "截图"

    IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    try:
        files = sorted((f for f in snap_dir.iterdir()
                        if f.is_file() and f.suffix.lower() in IMG_EXT),
                       key=lambda f: f.stat().st_mtime, reverse=True) if snap_dir.exists() else []
    except OSError:
        files = []

    payload = {
        "date": day,
        "total": len(files),
        "recent": [f.name for f in files[:5]],
    }
    with _TODAY_LOCK:
        _TODAY_CACHE["ts"] = now
        _TODAY_CACHE["data"] = payload
    return payload


@app.route("/api/today")
def api_today():
    return jsonify(_today_payload())


@app.route("/api/quick/status")
def api_quick_status():
    """手机上传成功率轮询：这张错题截图识别成题入了没"""
    date = request.args.get("date") or today()
    names = []
    for raw in request.args.getlist("names"):            # 支持重复参数 + 逗号分隔
        names.extend(n.strip() for n in raw.split(",") if n.strip())
    st = {}
    m = _quick_mod()
    if m is not None:
        try:
            st = m.load_state(date)
        except Exception:
            st = {}
    items = {}
    for n in names:
        e = st.get(n) or {}
        items[n] = {
            "state": e.get("state", ""),
            "nums": e.get("nums") or [],
            "title": e.get("title", ""),
            "error": e.get("error", ""),
        }
    pending = sum(1 for v in st.values()
                  if isinstance(v, dict) and v.get("state") in ("pending", "running"))
    return jsonify({"date": date, "items": items, "pending": pending,
                    "quick_error": _QUICK["err"]})


@app.route("/manifest.webmanifest")
def manifest():
    """PWA 清单：让网页能像 App 一样全屏运行"""
    payload = {
        "name": "手机收图 — Learning Loop",
        "short_name": "收图",
        "description": "手机拍照直接落到电脑错题库",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "var(--page)",
        "theme_color": "var(--page)",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return app.response_class(
        json.dumps(payload, ensure_ascii=False),
        mimetype="application/manifest+json",
    )


@app.route("/icon-<int:size>.png")
def icon(size: int):
    if size not in (180, 192, 256, 512):
        abort(404)
    p = make_icon(size)
    return send_from_directory(str(ICON_CACHE), p.name, mimetype="image/png")


_ACTIVE_PORT = {"port": 5000}


@app.route("/ping")
def ping():
    """连接自检：手机能打开这个就说明链路通了"""
    port = _ACTIVE_PORT["port"]
    ip = get_lan_ip()
    urls = [build_url(x, port) for x in get_lan_ips()]
    for h in get_host_names():
        u = build_url(h, port)
        if u not in urls:
            urls.append(u)
    return jsonify({
        "ok": True,
        "server": "phone_collect",
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "client_ip": request.remote_addr,
        "date": today(),
        "url": build_url(ip, port),
        "urls": urls,
    })


@app.route("/thumb/<mode>/<path:name>")
def thumb(mode: str, name: str):
    """原图预览（两种模式都在 02_错题文件/<日期>/截图/）"""
    if mode not in ("page", "snap"):
        abort(404)
    folder = MISTAKE_DIR / today() / "截图"
    if not re.match(r'^[\w\u4e00-\u9fff\-\.]+$', name):
        abort(400)
    return send_from_directory(str(folder), name)


# ===== 本机 IP（ctypes，~14ms）=====

def _ifaces_ctypes() -> list:
    """Windows: GetAdaptersAddresses 直接拿网卡+IP+网关（比 PowerShell 快 500 倍）"""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes as wt

        iphlpapi = ctypes.WinDLL("iphlpapi.dll")
        AF_UNSPEC = 0
        GAA_FLAG_INCLUDE_GATEWAYS = 0x80
        ERROR_BUFFER_OVERFLOW = 111

        class SOCKADDR(ctypes.Structure):
            _fields_ = [("sa_family", ctypes.c_ushort), ("sa_data", ctypes.c_ubyte * 26)]

        class SOCKET_ADDRESS(ctypes.Structure):
            _fields_ = [("lpSockaddr", ctypes.POINTER(SOCKADDR)),
                        ("iSockaddrLength", ctypes.c_int)]

        class IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
            pass

        IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
            ("Length", ctypes.c_ulong), ("Flags", wt.DWORD),
            ("Next", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
            ("Address", SOCKET_ADDRESS),
            ("PrefixOrigin", ctypes.c_int), ("SuffixOrigin", ctypes.c_int),
            ("DadState", ctypes.c_int), ("ValidLifetime", ctypes.c_ulong),
            ("PreferredLifetime", ctypes.c_ulong), ("LeaseLifetime", ctypes.c_ulong),
            ("OnLinkPrefixLength", ctypes.c_ubyte),
        ]

        class IP_ADAPTER_ADDRESSES(ctypes.Structure):
            pass

        IP_ADAPTER_ADDRESSES._fields_ = [
            ("Length", ctypes.c_ulong), ("IfIndex", wt.DWORD),
            ("Next", ctypes.POINTER(IP_ADAPTER_ADDRESSES)),
            ("AdapterName", ctypes.c_char_p),
            ("FirstUnicastAddress", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
            ("FirstAnycastAddress", ctypes.c_void_p),
            ("FirstMulticastAddress", ctypes.c_void_p),
            ("FirstDnsServerAddress", ctypes.c_void_p),
            ("DnsSuffix", wt.LPWSTR), ("Description", wt.LPWSTR), ("FriendlyName", wt.LPWSTR),
            ("PhysicalAddress", ctypes.c_ubyte * 8),
            ("PhysicalAddressLength", wt.DWORD),
            ("Flags", wt.DWORD), ("Mtu", wt.DWORD),
            ("IfType", wt.DWORD), ("OperStatus", ctypes.c_int),
            ("Ipv6IfIndex", wt.DWORD),
            ("ZoneIndices", wt.DWORD * 16),
            ("FirstPrefix", ctypes.c_void_p),
            ("TransmitLinkSpeed", ctypes.c_ulonglong),
            ("ReceiveLinkSpeed", ctypes.c_ulonglong),
            ("FirstWinsServerAddress", ctypes.c_void_p),
            ("FirstGatewayAddress", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS)),
        ]

        size = ctypes.c_ulong(15000)
        buf = ctypes.create_string_buffer(size.value)
        rc = iphlpapi.GetAdaptersAddresses(
            AF_UNSPEC, GAA_FLAG_INCLUDE_GATEWAYS, None, buf, ctypes.byref(size))
        if rc == ERROR_BUFFER_OVERFLOW:
            buf = ctypes.create_string_buffer(size.value)
            rc = iphlpapi.GetAdaptersAddresses(
                AF_UNSPEC, GAA_FLAG_INCLUDE_GATEWAYS, None, buf, ctypes.byref(size))
        if rc != 0:
            return []

        out = []
        p = ctypes.cast(buf, ctypes.POINTER(IP_ADAPTER_ADDRESSES))
        while p:
            a = p.contents
            ips = []
            u = a.FirstUnicastAddress
            while u:
                sa = u.contents.Address.lpSockaddr
                if sa and sa.contents.sa_family == socket.AF_INET:
                    raw = bytes(sa.contents.sa_data)
                    if len(raw) >= 6:
                        ips.append(socket.inet_ntoa(raw[2:6]))
                u = u.contents.Next
            try:
                name = a.FriendlyName or ""
            except Exception:
                name = ""
            out.append({
                "name": name,
                "type": int(a.IfType),
                "status": int(a.OperStatus),
                "ips": ips,
                "gateway": bool(a.FirstGatewayAddress),
            })
            p = a.Next
        return out
    except Exception:
        return []


def _ips_from_sockets() -> list:
    """备选方案：没 ctypes 时的朴素探测"""
    cands = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith(("127.", "169.254.")):
                cands.add(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith(("127.", "169.254.")):
                cands.add(ip)
        finally:
            s.close()
    except OSError:
        pass
    return sorted(cands)


def _ips_from_ctypes() -> list:
    """挑可用的局域网 IP：网卡 Up + 有网关 + 非回环 + 非蜂窝；WiFi(71) 优先"""
    scored = []
    for a in _ifaces_ctypes():
        if a["status"] != 1:                       # IF_OPER_STATUS_UP
            continue
        if a["type"] in (24, 53, 6):               # loopback / tunnel / ethernet-over-usb
            continue
        if a["type"] in (243, 244):                # WWAN（蜂窝），手机走不到
            continue
        if not a["gateway"]:
            continue
        for ip in a["ips"]:
            if ip.startswith(("127.", "169.254.")) or ip == "0.0.0.0":
                continue
            scored.append((0 if a["type"] == 71 else 1, ip))
    scored.sort()
    return [ip for _, ip in scored]


def _ips_from_powershell() -> list:
    """最后兜底（慢，~7s）：仅在 ctypes + sockets 都拿不到 IP 时才用"""
    ps = r"""
Get-NetIPConfiguration | Where-Object { $_.IPv4Address } | ForEach-Object {
  $a = $_ | Get-NetAdapter -ErrorAction SilentlyContinue
  [PSCustomObject]@{
    Name   = $_.InterfaceAlias
    Media  = if ($a) { ($a.MediaType -join ',') } else { '' }
    Status = if ($a) { $a.Status } else { '' }
    IP     = ($_.IPv4Address | Select-Object -First 1).IPAddress
    GW     = $_.IPv4DefaultGateway.NextHop
  }
} | ConvertTo-Json -Compress
"""
    try:
        import subprocess
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=25,
            encoding="utf-8", errors="replace",
        )
        raw = (r.stdout or "").strip()
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
    except Exception:
        return []

    scored = []
    for d in data:
        ip = (d.get("IP") or "").strip()
        status = str(d.get("Status") or "").strip()
        media = str(d.get("Media") or "")
        gw = str(d.get("GW") or "").strip()
        if not ip or ip.startswith(("127.", "169.254.")):
            continue
        if status.lower() != "up":
            continue
        if not gw or gw.lower() == "none":
            continue
        if "Wwan" in media or "WWAN" in media:
            continue
        scored.append((0 if "802.11" in media else 1, ip))
    scored.sort()
    return [ip for _, ip in scored]


_IP_CACHE = {"ips": [], "ts": 0.0}


def get_lan_ips(max_age: float = 30.0) -> list:
    """本机可用的局域网 IPv4（真实 WiFi 网卡排最前），结果缓存 max_age 秒"""
    now = time.time()
    if _IP_CACHE["ips"] and now - _IP_CACHE["ts"] < max_age:
        return _IP_CACHE["ips"]
    ips = _ips_from_ctypes() or _ips_from_sockets()
    if not ips:
        ips = _ips_from_powershell()
    if ips:
        _IP_CACHE["ips"] = ips
        _IP_CACHE["ts"] = now
    return ips


def get_lan_ip() -> str:
    """返回首选 IP"""
    ips = get_lan_ips()
    if ips:
        return ips[0]
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def get_host_names() -> list:
    """电脑名 / mDNS 名（IP 变了也能用的备用地址）"""
    try:
        h = socket.gethostname()
    except OSError:
        return []
    return [f"{h}.local", h] if h else []


# ===== 二维码 =====

def make_qr_png(url: str, out_name: str = "qr_latest.png", text: str = ""):
    """生成带网址文字的二维码图片，返回路径（写到私有目录，避免被看图软件锁住）

    out_name: 文件名（二维码地址每次都变，所以允许多个）；text: 图片下方显示的文字（默认用 url）
    """
    out = ICON_CACHE / out_name
    show = text or url
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        import qrcode
        from PIL import Image, ImageDraw, ImageFont

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=14,
            border=2,
        )
        qr.add_data(url)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

        qw, qh = qr_img.size
        pad_top, pad_bottom = 24, 78
        canvas = Image.new("RGB", (qw + 48, qh + pad_top + pad_bottom), "white")
        canvas.paste(qr_img, (24, pad_top))

        draw = ImageDraw.Draw(canvas)
        font_path = None
        for fp in (
            r"C:/Windows/Fonts/msyh.ttc",
            r"C:/Windows/Fonts/msyhbd.ttc",
            r"C:/Windows/Fonts/simhei.ttf",
            r"C:/Windows/Fonts/arial.ttf",
        ):
            if os.path.exists(fp):
                font_path = fp
                break

        def _font(sz):
            if not font_path:
                return ImageFont.load_default()
            try:
                return ImageFont.truetype(font_path, sz)
            except OSError:
                return ImageFont.load_default()

        # 长网址（公网隧道带口令）可能比二维码还宽 → 自动缩字号，不行再拆两行
        lines = [show]
        font = None
        for sz in (26, 22, 19, 16, 14):
            f = _font(sz)
            if max(draw.textlength(x, font=f) for x in lines) <= canvas.width - 24:
                font = f
                break
        if font is None:
            parts = show.split("/", 1)
            lines = [parts[0]] + (["/" + parts[1]] if len(parts) > 1 else [])
            font = _font(16)
        y = qh + pad_top + 14
        for ln in lines:
            tw = draw.textlength(ln, font=font)
            draw.text(((canvas.width - tw) / 2, y), ln, fill="black", font=font)
            y += 26

        canvas.save(out)
        return out
    except Exception as e:
        _log(f"  （二维码图片生成失败: {e}）")
        return None


def print_qr(url: str):
    """生成二维码图片（供看板显示），并在终端也画一份"""
    png = make_qr_png(url)
    if png:
        _log(f"  二维码图片: {png.name}（看板/文件里可查看，手机直接扫）")

    try:
        import qrcode
    except ImportError:
        return
    try:
        if getattr(sys.stdout, "encoding", "").lower() not in ("utf-8", "utf8"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
    except UnicodeEncodeError:
        _log("  （当前终端不支持二维码显示，用弹出的图片扫即可）")
    except Exception:
        pass


# ===== 启动辅助 =====

def load_state() -> dict:
    try:
        if STATE_FILE.exists():
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_state(d: dict):
    try:
        STATE_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def port_free(port: int) -> bool:
    """端口是否可用。Windows 上必须用 SO_EXCLUSIVEADDRUSE：
    否则「别处已在 127.0.0.1:port 监听」时 bind 0.0.0.0 仍会成功（假空闲）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        s.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pick_port(preferred) -> int:
    """按优先顺序找一个能绑定的端口；都不行返回 0"""
    for p in preferred:
        if port_free(p):
            return p
    return 0


def build_url(ip: str, port: int) -> str:
    """80 端口不带端口号，看起来更像正常网址"""
    return f"http://{ip}" if port == 80 else f"http://{ip}:{port}"


def probe_running(ports) -> str:
    """端口被占时，看是不是已有收图服务在跑（返回它的地址）"""
    import urllib.request
    for p in ports:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/ping", timeout=1.5) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if d.get("server") == "phone_collect":
                return get_lan_ips() and build_url(get_lan_ip(), p) or f"http://127.0.0.1:{p}"
        except Exception:
            continue
    return ""


def main():
    global QUIET

    ap = argparse.ArgumentParser(description="手机拍照收图服务")
    ap.add_argument("--port", default="auto",
                    help="端口：默认 auto（依次尝试 80 → 8080 → 5000）")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--quiet", action="store_true", help="不打印（后台常驻）")
    ap.add_argument("--access-key", default="",
                    help="公网隧道访问口令：经隧道进来的请求要带 ?k=口令（局域网直连不受影响）")
    ap.add_argument("--no-addr-file", action="store_true",
                    help="不要改写「手机收图_当前地址.txt」（公网隧道专用实例用）")
    args = ap.parse_args()
    QUIET = bool(args.quiet)
    global ACCESS_KEY
    ACCESS_KEY = (args.access_key or os.environ.get("PHONE_COLLECT_KEY", "")).strip()

    if str(args.port).lower() == "auto":
        candidates = [80, 8080, 5000]
    else:
        candidates = [int(args.port)]

    port = pick_port(candidates)
    if port == 0:
        url = probe_running(candidates)
        if url:
            _log(f"收图服务已在运行: {url}")
            return 0
        _log(f"端口都被占用了（{candidates}），但本机没有收图服务在跑。"
             f"请关掉占用端口的程序，或指定 --port 8081")
        return 1

    _ACTIVE_PORT["port"] = port
    ip = get_lan_ip()
    url = build_url(ip, port)
    all_ips = get_lan_ips()

    state = load_state()
    old_ip = state.get("last_ip", "")
    ip_changed = bool(old_ip) and old_ip != ip
    state["last_ip"] = ip
    save_state(state)

    if not args.no_addr_file:
        try:
            (BASE / "手机收图_当前地址.txt").write_text(
                f"手机浏览器打开：{url}\n"
                f"（更新于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}）\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    _log()
    _log("=" * 58)
    _log("  📱 手机拍照收图服务 已启动（v2 极速版）")
    _log("=" * 58)
    _log(f"  手机浏览器打开:  {url}")
    if len(all_ips) > 1:
        _log()
        _log("  万一连不上，换下面这几个试试:")
        for other in all_ips[1:]:
            _log(f"      {build_url(other, port)}")
    for h in get_host_names():
        _log(f"  （IP 变了也能用）  {build_url(h, port)}")
    if ip_changed:
        _log()
        _log(f"  [!] 电脑 IP 变了:  {old_ip}  ->  {ip}")
        _log("      手机桌面图标失效的话，重新扫一次二维码")
    _log()
    _log("  前提: 手机和电脑连同一个 WiFi，手机用系统浏览器打开")
    _log(f"  入库位置: 02_错题文件/{today()}/截图/（截图 / 红框整页 都自动识别）")
    _log()
    _log("  手机端：点「拍照」或「相册多选」→ 自动上传，无需其它操作")
    _log("  按 Ctrl+C 停止")
    _log("=" * 58)
    _log()
    print_qr(url)
    _log()

    # 后台扇错题截图→错题集的 worker（幂等，顺手处理上次遗留的待识别截图）
    threading.Thread(target=_quick_boot, daemon=True).start()

    app.run(host=args.host, port=port, debug=False, threaded=True, use_reloader=False)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
