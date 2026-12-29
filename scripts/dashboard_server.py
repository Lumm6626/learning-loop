# -*- coding: utf-8 -*-
"""
📊 学习总控台 — 看板 + 全流程操作一体化
==========================================================
项目 = 「02_错题文件/YYYY-MM-DD」日期文件夹（图片都在它的 截图/ 里）。
所有操作都在这个页面里完成，不需要再去双击 bat：

  · 收图服务：一键启动/停止，二维码直接显示在页面上
  · 项目流程：收图 → 识别（红框整页 / 截图 自动判断）→ 审核 → 定稿
  · 出题 / 批改：可选，不在默认流程里（命令行 --stage practice 才会用到）
  · 打开文件夹：手动整理时直达对应目录

  · 页面 UI 在 scripts/dashboard_ui.py（手机 + PC 自适应，项目管 + 5 步向导）

用法:
  python scripts/dashboard_server.py --port 8765
"""

import os
import re
import sys
import json
import time
import shutil
import socket
import argparse
import threading
import subprocess
import urllib.request
import webbrowser
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

# pythonw 启动时无控制台，sys.stdout/stderr 为 None，补占位避免崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from flask import Flask, jsonify, send_file, request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grading as G  # noqa: E402  批改记录 / 学习档案

BASE = Path(__file__).resolve().parent.parent
RAW_DIR = BASE / "01_原始素材"
MISTAKE_DIR = BASE / "02_错题文件"
PRACTICE_DIR = BASE / "03_练习题"
ARCHIVE_DIR = BASE / "学习档案"
REPEAT_DIR_NAME = "重复错题"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
MAX_IMPORT_FILE_BYTES = 30 * 1024 * 1024      # 单张导入上限（看图软件导出的大图也够）

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
app.config["MAX_CONTENT_LENGTH"] = 400 * 1024 * 1024   # 批量导入错题图用

# ==================== 任务执行 ====================

JOBS = {}          # job_id -> {"cmd": str, "lines": deque, "running": bool, "rc": int|None}
JOBS_LOCK = threading.Lock()
COLLECT = {"proc": None}   # 收图服务进程（单例）


def _spawn(cmd: list, cwd: Path) -> str:
    """后台跑一个脚本，捕获输出。返回 job_id"""
    job_id = uuid.uuid4().hex[:8]
    lines = deque(maxlen=400)
    with JOBS_LOCK:
        JOBS[job_id] = {"cmd": " ".join(str(c) for c in cmd),
                        "lines": lines, "running": True, "rc": None}
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"      # 子脚本输出统一 utf-8，避免日志乱码
    env["PYTHONUTF8"] = "1"
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", *cmd],
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception as e:
        lines.append(f"[启动失败] {e}")
        with JOBS_LOCK:
            JOBS[job_id]["running"] = False
            JOBS[job_id]["rc"] = -1
        return job_id

    with JOBS_LOCK:
        JOBS[job_id]["proc"] = proc

    def _reader():
        try:
            for raw in proc.stdout:
                for ln in raw.splitlines():
                    if ln.strip():
                        lines.append(ln.rstrip())
        except Exception:
            pass
        finally:
            rc = proc.wait()
            with JOBS_LOCK:
                JOBS[job_id]["running"] = False
                JOBS[job_id]["rc"] = rc

    threading.Thread(target=_reader, daemon=True).start()
    return job_id


def _tunnel_url(max_age: float = 12 * 3600) -> str:
    """公网隧道（公网隧道.bat）正在跑的话，返回它的公网网址（带口令）

    文件第2行是隧道专用收图实例的本地端口；那个端口不再监听 → 说明窗口已被关掉，
    当作已失效（顺手删文件），不会把一个已经作废的网址/二维码展示给用户。
    """
    p = BASE / "_tunnel_url.txt"
    try:
        if not p.exists() or (time.time() - p.stat().st_mtime) > max_age:
            return ""
        lines = p.read_text(encoding="utf-8").splitlines()
        if not lines or not lines[0].startswith("http"):
            return ""
        port = 0
        if len(lines) > 1:
            try:
                port = int(lines[1].strip())
            except ValueError:
                port = 0
        if port and port not in _listening_ports():
            try:
                p.unlink()
            except OSError:
                pass
            return ""
        return lines[0].strip()
    except OSError:
        return ""


def _collect_url() -> str:
    """当前对外地址：优先公网隧道，其次局域网地址文件"""
    t = _tunnel_url()
    if t:
        return t
    p = BASE / "手机收图_当前地址.txt"
    try:
        m = re.search(r"http://[\d.:]+", p.read_text(encoding="utf-8"))
        return m.group(0) if m else ""
    except OSError:
        return ""


def _collect_running() -> bool:
    job_id = COLLECT.get("job_id")
    if job_id:
        with JOBS_LOCK:
            j = JOBS.get(job_id)
            proc = j.get("proc") if j else None
        if proc and proc.poll() is None:
            return True
    return _collect_alive()


_COLLECT_PORTS = (80, 8080, 5000)
_ALIVE_CACHE = {"ts": 0.0, "alive": False}


def _listening_ports() -> set:
    """一次 netstat 看哪些端口在听（~80ms）"""
    out = set()
    try:
        r = subprocess.run(
            ["netstat", "-ano"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=8,
        )
        for line in (r.stdout or "").splitlines():
            if "LISTENING" not in line:
                continue
            for p in _COLLECT_PORTS:
                if f":{p} " in line:
                    out.add(p)
    except Exception:
        pass
    return out


_QUICK_BOOTED = {"done": False}


def _start_quick_worker():
    """在本进程也起一份「错题截图 → 错题集」worker

    与手机收图服务里的那份用系统文件锁互斥，谁先抢到谁干活；
    这样即使收图服务没在跑（或跑的是旧版），看板导入的图也有人识别。
    """
    if _QUICK_BOOTED["done"]:
        return

    def _run():
        try:
            import quick_mistakes as QM
            QM.start_worker()
            QM.kick()
            _QUICK_BOOTED["done"] = True      # 真的起来了才算成功（失败可以重试）
        except Exception:
            pass

    threading.Thread(target=_run, name="dash-quick-boot", daemon=True).start()


def _pick_folder(title: str = "选择错题图片所在文件夹"):
    """弹 Windows 原生「选择文件夹」对话框（tkinter 子进程，避开 Flask 线程问题）

    返回：选中的路径；"" = 用户取消；None = 弹框失败（例如无 tkinter）
    注意子进程要 -X utf8，否则中文路径经管道回来会变 cp936 乱码。
    """
    code = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw()\n"
        "try: r.attributes('-topmost', True)\n"
        "except Exception: pass\n"
        "print(filedialog.askdirectory(title=%r) or '', end='')\n" % title
    )
    try:
        r = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", code],
            capture_output=True, text=True, timeout=600,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return (r.stdout or "").strip()


def _import_kick(date: str) -> None:
    """导入完成后叫醒识别 worker（收图服务里的 / 看板自己的，谁抢到文件锁谁干）"""
    try:
        _start_quick_worker()
        import quick_mistakes as QM
        QM.request_dates([date])       # 非今天/无人监听的日期也保证会被扫到
        QM.kick()
    except Exception:
        pass


def _import_label(n: int, skipped: int, date: str, unit: str = "张") -> str:
    return (f"📁 已导入 {n} {unit} → 02_错题文件/{date}/截图/"
            + (f"（跳过重复 {skipped} {unit}）" if skipped else "")
            + ("，正在识别并入错题集…" if n else ""))


@app.route("/api/import_folder", methods=["POST"])
def api_import_folder():
    """从电脑文件夹导入错题图片 → 自动识别并入错题集

    body: {date?: "YYYY-MM-DD", path?: "D:/xxx"}
      path 不传 → 弹系统选文件夹框；传了 → 直接用它（方便脚本/重试）
    """
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or "").strip()
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    elif not DATE_RE.match(date):
        return jsonify({"ok": False, "error": f"日期格式不对: {date}"}), 400
    mode = data.get("mode") if data.get("mode") in ("snap", "page") else "snap"
    path = (data.get("path") or "").strip()
    if not path:
        picked = _pick_folder(f"选择要导入的图片文件夹（{'整页红框图' if mode == 'page' else '错题截图'} → {date}）")
        if picked is None:
            return jsonify({"ok": False,
                            "error": "打不开文件夹选择框（可改用命令行：python scripts/quick_mistakes.py --import \"D:/错题图\"）"})
        if not picked:
            return jsonify({"ok": False, "cancelled": True,
                            "error": "已取消：没有选择文件夹"})
        path = picked
    try:
        import quick_mistakes as QM
    except Exception as e:
        return jsonify({"ok": False, "error": f"quick_mistakes 加载失败: {e}"}), 500
    try:
        res = QM.import_folder(path, date, mode=mode)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    n, skipped = len(res["copied"]), len(res["skipped"])
    _import_kick(date)
    return jsonify({"ok": True, "label": _import_label(n, skipped, date),
                    "date": date, "copied": n, "skipped": skipped,
                    "scanned": res["scanned"]})


@app.route("/api/import_upload", methods=["POST"])
def api_import_upload():
    """浏览器「多选图片文件」导入（form: date + 多个 files）→ 自动识别并入错题集"""
    date = (request.form.get("date") or "").strip()
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    elif not DATE_RE.match(date):
        return jsonify({"ok": False, "error": f"日期格式不对: {date}"}), 400

    files = request.files.getlist("files")
    if not files:
        return jsonify({"ok": False, "error": "没有收到图片"}), 400

    items, too_big = [], []
    for f in files:
        if not f or not f.filename:
            continue
        data = f.read(MAX_IMPORT_FILE_BYTES + 1)
        if len(data) > MAX_IMPORT_FILE_BYTES:
            too_big.append(f.filename)
            continue
        items.append((f.filename, data))
    if not items:
        msg = (f"图片太大（>{MAX_IMPORT_FILE_BYTES // (1024 * 1024)}MB）: "
               + "、".join(too_big[:3])) if too_big else "没有有效图片"
        return jsonify({"ok": False, "error": msg}), 400

    try:
        import quick_mistakes as QM
    except Exception as e:
        return jsonify({"ok": False, "error": f"quick_mistakes 加载失败: {e}"}), 500
    mode = request.form.get("mode") if request.form.get("mode") in ("snap", "page") else "snap"
    try:
        res = QM.import_bytes(items, date, mode=mode)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    n, skipped = len(res["copied"]), len(res["skipped"])
    _import_kick(date)
    label = _import_label(n, skipped, date)
    if too_big:
        label += f"；{len(too_big)} 张太大已跳过"
    return jsonify({"ok": True, "label": label, "date": date,
                    "copied": n, "skipped": skipped, "scanned": res["scanned"]})


def _is_phone_collect(port: int) -> bool:
    """这个端口上跑的是不是「手机收图」服务（避免误杀 80/5000 上的其它程序）"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d.get("server") == "phone_collect"
    except Exception:
        return False


def _collect_alive(max_age: float = 6.0) -> bool:
    """探测收图服务是否在跑（含开机自启 / 手动 bat 启动的实例）"""
    now = time.time()
    if now - _ALIVE_CACHE["ts"] < max_age:
        return _ALIVE_CACHE["alive"]
    alive = False
    for port in _listening_ports():
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if d.get("server") == "phone_collect":
                alive = True
                break
        except Exception:
            continue
    _ALIVE_CACHE.update(ts=now, alive=alive)
    return alive


def _ensure_collect() -> bool:
    """确保收图服务在跑（已在跑就不重复启动）。返回是否新启动"""
    if _collect_running():
        return False
    job = _spawn(["scripts/phone_collect.py", "--port", "auto"], BASE)
    COLLECT["job_id"] = job
    _ALIVE_CACHE.update(ts=0.0, alive=True)
    return True


def _stop_spawned_collect():
    """只结束本看板启动的子进程（开机自启的副本留着，手机还能继续传）"""
    job_id = COLLECT.get("job_id")
    if not job_id:
        return
    with JOBS_LOCK:
        j = JOBS.get(job_id)
        proc = j.get("proc") if j else None
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass
    COLLECT["job_id"] = None
    _ALIVE_CACHE.update(ts=0.0, alive=False)


# ==================== 状态扫描 ====================

def _images(folder: Path) -> list:
    if not folder.is_dir():
        return []
    return sorted([f for f in folder.iterdir()
                   if f.is_file() and f.suffix.lower() in IMAGE_EXTS])


def _latest_json(folder: Path, pattern: str) -> dict:
    p = _latest_path(folder, pattern)
    if not p:
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _latest_path(folder: Path, pattern: str):
    files = sorted(folder.glob(pattern)) if folder.is_dir() else []
    return files[-1] if files else None


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _review_file(date: str) -> Path:
    return MISTAKE_DIR / date / "审核状态.json"


def _repeat_state() -> dict:
    data = _read_json(ARCHIVE_DIR / "重复错题.json")
    if not data:
        return {"scanned_at": "", "repeated_count": 0, "top": []}
    rep = data.get("repeated") or []
    return {
        "scanned_at": data.get("scanned_at", ""),
        "repeated_count": data.get("repeated_count", len(rep)),
        "min_count": data.get("min_count", 2),
        "top": [{"label": r.get("label", "")[:90],
                 "target": r.get("target", "")[:70],
                 "wrong_count": r.get("wrong_count", 0),
                 "dates": r.get("dates", [])} for r in rep[:6]],
        "report": data.get("report", ""),
    }


def _project_name_file(date: str) -> Path:
    """项目元信息（名称/学科）存放位置：02_错题文件/<日期>/.project.json"""
    return MISTAKE_DIR / date / ".project.json"


def _project_info(date: str) -> dict:
    """读项目元信息（name / subject）；旧位置（01_原始素材/<日期>/.project.json）自动迁移过来"""
    f = _project_name_file(date)
    old = RAW_DIR / date / ".project.json"
    try:
        if not f.exists() and old.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(f))
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8")) or {}
            return {"name": (d.get("name") or "").strip(),
                    "subject": (d.get("subject") or "").strip()}
    except Exception:
        pass
    return {"name": "", "subject": ""}


def _save_project_info(date: str, **kw) -> dict:
    """只更新传入的字段（name / subject），写到 02_错题文件/<日期>/.project.json"""
    cur = _project_info(date)
    for k in ("name", "subject"):
        if k in kw:
            cur[k] = (kw.get(k) or "").strip()[:60]
    f = _project_name_file(date)
    try:
        if cur["name"] or cur["subject"]:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        elif f.exists():
            f.unlink()
    except OSError:
        pass
    return cur


def _project_name(date: str) -> str:
    """读用户给项目起的名字（没起过就返回空串）"""
    return _project_info(date)["name"]


def _stray_images(date: str) -> list:
    """放在 02_错题文件/<日期>/ 根目录的图片（不在 截图/ 里，系统扫不到）——
    看板会提醒并提供「一键移入 截图/ 并识别」。"""
    return _images(MISTAKE_DIR / date)


def _project_docs(date: str) -> dict:
    """项目里已经生成的文件（给 UI 的文件卡片用）"""
    d = MISTAKE_DIR / date / "文档"

    def _latest_name(folder: Path, pat: str) -> str:
        p = _latest_path(folder, pat)
        return p.name if p else ""

    return {
        "set_docx": _latest_name(d, "错题集_*.docx"),
        "set_md": _latest_name(d, "错题集_*.md"),
        "data_docx": _latest_name(d, "错题数据_*.docx"),
        "data_md": _latest_name(d, "错题数据_*.md"),
        "json": _latest_name(d, "错题数据_*.json"),
    }


def _image_states(date: str):
    """每张图的识别状态（统一口径，scan_state 和 /api/project/<date> 都用它）

    done / failed / running / pending：来自 `截图/_quick_state.json`
    legacy  done：旧版 pipeline 识别的图（json 里已有引用）
    skipped 旧版遗留：日期已经有错题 JSON，但这些图没产生题目（不再当「待识别」来提醒）
    """
    snap = _images(MISTAKE_DIR / date / "截图")
    quick = _read_json(MISTAKE_DIR / date / "截图" / "_quick_state.json")
    mj_path = _latest_path(MISTAKE_DIR / date / "文档", "错题数据_*.json")
    mj = _read_json(mj_path) if mj_path else {}
    by_src = {}
    for i, q in enumerate(mj.get("questions") or []):
        src = q.get("_source_image")
        if src:
            by_src.setdefault(src, []).append(i + 1)
    has_json = bool(mj)
    src_mode = {}
    for q in mj.get("questions") or []:
        src = q.get("_source_image")
        if src and src not in src_mode:
            src_mode[src] = "shot" if q.get("_shot_image") else "redbox"
    now = time.time()
    items = []
    for f in snap:
        e = quick.get(f.name)
        if isinstance(e, dict) and e.get("state"):
            stt = e["state"]
            if stt == "running" and now - float(e.get("ts") or 0) >= 600:
                stt = "pending"        # 卡死的 running 当待识别
            items.append({"name": f.name, "state": stt,
                          "mode": e.get("mode") or src_mode.get(f.name, ""),
                          "nums": e.get("nums") or [], "title": e.get("title") or "",
                          "error": e.get("error") or ""})
        elif f.name in by_src:
            items.append({"name": f.name, "state": "done",
                          "mode": src_mode.get(f.name, "legacy"),
                          "nums": by_src[f.name], "title": "", "error": ""})
        else:
            # 既没有 quick 记录、也没被现有 JSON 引用 → 还没识别（含手拷进来的新图）
            items.append({"name": f.name, "state": "pending",
                          "mode": "", "nums": [], "title": "", "error": ""})
    return snap, items, mj_path, mj


def _project_state(p: dict) -> tuple:
    """项目主状态（UI 徽章 / 筛选 / 下一步）

    todo 未开始 → identify 待识别(含识别中/失败) → review 待审核 → done 已完成
    """
    q_pend = p.get("quick_pending", 0)
    q_fail = p.get("quick_failed", 0)
    q_run = p.get("quick_running", 0)
    if p["mistakes"] == 0:
        if p["collected"] == 0:
            return "todo", "未开始"
        if q_run:
            return "identify", "识别中"
        if q_fail:
            return "identify", "识别失败"
        if q_pend:
            return "identify", "待识别"
        return "identify", "识别无结果"
    # 已经有错题了，还有新图/失败图没处理 → 继续识别
    if q_run:
        return "identify", "识别中"
    if q_pend:
        return "identify", "待识别新图"
    # 已经有题了：个别图失败不盖住整体状态（失败数在看板里单独提示重试）
    if not p.get("reviewed_at"):
        return "review", "待审核"
    return "done", "已完成"


def scan_state() -> dict:
    """扫描文件系统，以「项目日期」为项目

    唯一图源：`02_错题文件/<日期>/截图/`
      · 错题截图（没有红框）→ 整张识别
      · 整页试卷（红框圈错题）→ 逐红框裁剪识别
    识别状态看 `截图/_quick_state.json`；产物在 `文档/`。
    """
    # ---- 收集项目日期 ----
    date_set = set()
    if MISTAKE_DIR.is_dir():
        for x in MISTAKE_DIR.iterdir():
            if not x.is_dir() or not re.match(r"\d{4}-\d{2}-\d{2}", x.name):
                continue
            if (_images(x / "截图") or (x / "文档").is_dir()
                    or (x / ".project.json").exists()):
                date_set.add(x.name)

    projects = []
    for date in sorted(date_set, reverse=True):
        p = {"date": date}
        info = _project_info(date)
        p["subject"] = info["subject"]
        p["name"] = info["name"]

        # ---- 图片与识别状态（只看 02_错题文件/<日期>/截图/）----
        snap_imgs, img_items, mj_path, mj = _image_states(date)
        p["snap_total"] = len(snap_imgs)
        p["collected"] = len(snap_imgs)
        p["quick_done"] = sum(1 for x in img_items if x["state"] == "done")
        p["quick_failed"] = sum(1 for x in img_items if x["state"] == "failed")
        p["quick_running"] = sum(1 for x in img_items if x["state"] == "running")
        p["quick_pending"] = sum(1 for x in img_items if x["state"] == "pending")
        p["quick_skipped"] = sum(1 for x in img_items if x["state"] == "skipped")

        p["mistakes"] = mj.get("total_questions", 0)
        p["mistakes_json"] = mj_path.name if mj_path else ""
        p["mistakes_at"] = (datetime.fromtimestamp(mj_path.stat().st_mtime)
                            .strftime("%m-%d %H:%M")) if mj_path else ""

        rev = _read_json(_review_file(date))
        p["reviewed_at"] = rev.get("reviewed_at", "")

        # 可选的练习/批改（不在默认流程里，仅统计用）
        attempts = G.list_attempts(date)
        p["practice_sets"] = len(attempts)
        pj = _latest_json(PRACTICE_DIR / date, "练习题_*_答案.json")
        p["practice"] = len(pj) if isinstance(pj, dict) else 0
        gr = G.load_attempts(date)
        p["graded"] = len(gr)

        # 三步进度：收图 / 识别 / 审核
        checks = [p["collected"] > 0, p["mistakes"] > 0, bool(p["reviewed_at"])]
        p["done"] = sum(1 for c in checks if c)
        p["pct"] = round(p["done"] / len(checks) * 100)

        if p["collected"] == 0 and p["mistakes"] == 0:
            p["next"] = "上传错题图片（错题截图，或带红框的整页图）"
        elif p["quick_running"]:
            p["next"] = f"{p['quick_running']} 张正在识别…"
        elif p["quick_failed"] and p["mistakes"] == 0:
            p["next"] = f"{p['quick_failed']} 张识别失败 → 去「② 识别」页重试"
        elif p["mistakes"] == 0 and p["quick_pending"]:
            p["next"] = f"{p['quick_pending']} 张待识别（后台会自动识别，也可手动点「识别」）"
        elif p["mistakes"] == 0:
            p["next"] = "识别没出题 → 检查图片清晰度 / 红框后重新识别"
        elif p["quick_pending"]:
            p["next"] = f"还有 {p['quick_pending']} 张新图待识别"
        elif not p["reviewed_at"]:
            p["next"] = ("审核错题集 → 点「✅ 标记已审核」"
                         + (f"（另 {p['quick_failed']} 张识别失败，可去「② 识别」重试）"
                            if p["quick_failed"] else ""))
        else:
            p["next"] = "✓ 本轮完成（错题集已定稿）"

        p["docs"] = _project_docs(date)
        p["strays"] = len(_stray_images(date))
        p["state"], p["state_label"] = _project_state(p)
        projects.append(p)

    # ---- 孤儿日期：只在 03_练习题 出现 ----
    orphans = []
    if PRACTICE_DIR.is_dir():
        for d in PRACTICE_DIR.iterdir():
            if (d.is_dir() and re.match(r"\d{4}-\d{2}-\d{2}", d.name)
                    and d.name not in date_set):
                orphans.append(d.name)
    orphans = sorted(set(orphans), reverse=True)

    summary = {
        "projects": len(projects),
        "images": sum(p["collected"] for p in projects),
        "mistakes": sum(p["mistakes"] for p in projects),
        "practice": sum(p["practice"] for p in projects),
        "graded": sum(p["graded"] for p in projects),
        "finished": sum(1 for p in projects if p["pct"] >= 100),
        "collect_running": _collect_running(),
        "collect_url": _collect_url() if _collect_running() else "",
        "now": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return {"summary": summary, "projects": projects, "orphans": orphans,
            "repeat": _repeat_state(),
            "grade_count": sum(p["graded"] for p in projects)}


# ==================== 页面 ====================

# 页面模板已抽到 scripts/dashboard_ui.py（新 UI）
from dashboard_ui import PAGE  # noqa: E402,F401


# ==================== 路由 ====================

@app.route("/")
def index():
    return PAGE


@app.route("/favicon.ico")
def favicon():
    """避免浏览器控制台一直报 404"""
    return ("", 204)


@app.route("/api/status")
def api_status():
    return jsonify(scan_state())


@app.route("/api/project/adopt_strays", methods=["POST"])
def api_project_adopt_strays():
    """把误放在 02_错题文件/<日期>/ 根目录的图片移进 截图/，再交给后台识别

    根目录的图既不属于 01_原始素材（整页）也不属于 截图/（错题直入），
    系统扫不到，就会出现「文件夹里明明有图但没被识别」的情况。
    """
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or "").strip()
    if not DATE_RE.match(date):
        return jsonify({"ok": False, "error": "日期不合法"}), 400
    mis = MISTAKE_DIR / date
    shots = _stray_images(date)
    if not shots:
        return jsonify({"ok": True, "moved": 0, "label": "根目录没有散图"})
    dest = mis / "截图"
    moved, skipped = [], []
    try:
        dest.mkdir(parents=True, exist_ok=True)
        for f in shots:
            target = dest / f.name
            if target.exists():
                try:
                    same = (target.stat().st_size == f.stat().st_size
                            and target.read_bytes() == f.read_bytes())
                except OSError:
                    same = False
                if same:
                    f.unlink(missing_ok=True)        # 内容一样：根目录那份删掉即可
                    skipped.append(f.name)
                    continue
                n = 2
                while True:
                    cand = dest / f"{f.stem}_{n}{f.suffix}"
                    if not cand.exists():
                        target = cand
                        break
                    n += 1
            shutil.move(str(f), str(target))
            moved.append(target.name)
    except OSError as e:
        return jsonify({"ok": False, "error": f"移动失败: {e}"}), 500
    if moved:
        _import_kick(date)
    return jsonify({
        "ok": True, "moved": len(moved), "skipped": len(skipped),
        "names": moved,
        "label": (f"已移入 截图/ {len(moved)} 张"
                  + (f"（{len(skipped)} 张同名跳过）" if skipped else "")
                  + "，正在识别…"),
    })


@app.route("/api/project/name", methods=["POST"])
def api_project_name():
    """给项目（日期）起备注名 / 设学科；只写 .project.json，不动文件夹。"""
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or "").strip()
    if not PROJECT_RE.match(date):
        return jsonify({"error": "无效日期"}), 400
    kw = {}
    if "name" in data:
        kw["name"] = (data.get("name") or "").strip()[:60]
    if "subject" in data:
        kw["subject"] = (data.get("subject") or "").strip()[:30]
    if not kw:
        return jsonify({"error": "没有要保存的内容"}), 400
    try:
        info = _save_project_info(date, **kw)
    except Exception as e:
        return jsonify({"error": f"写入失败: {e}"}), 500
    parts = []
    if "name" in kw:
        parts.append(f"名称：{info['name'] or '（空）'}")
    if "subject" in kw:
        parts.append(f"学科：{info['subject'] or '（空）'}")
    return jsonify({"ok": True, "label": "已保存 · " + " · ".join(parts),
                    "name": info["name"], "subject": info["subject"]})


@app.route("/api/project/create", methods=["POST"])
def api_project_create():
    """新建项目：建 02_错题文件/<日期>/截图/（图片都放这里）和 .project.json（学科/名称）"""
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
    if not DATE_RE.match(date):
        return jsonify({"ok": False, "error": "日期格式应为 YYYY-MM-DD"}), 400
    subject = (data.get("subject") or "").strip()[:30]
    name = (data.get("name") or "").strip()[:60]
    proj_dir = MISTAKE_DIR / date
    existed = proj_dir.exists()
    try:
        (proj_dir / "截图").mkdir(parents=True, exist_ok=True)
        if subject or name:
            _save_project_info(date, subject=subject, name=name)
    except OSError as e:
        return jsonify({"ok": False, "error": f"创建失败: {e}"}), 500
    return jsonify({
        "ok": True, "date": date, "existed": existed,
        "label": (f"已打开已有项目 {date}" if existed else f"已新建项目 {date}"),
    })


@app.route("/api/project/<date>")
def api_project_detail(date):
    """单个项目的详情：图片 / 识别状态 / 错题 / 文档"""
    if not DATE_RE.match(date):
        return jsonify({"error": "日期不合法"}), 400
    state = scan_state()
    base = next((p for p in state["projects"] if p["date"] == date), {}) or {}

    snap, items, mj_path, mj = _image_states(date)
    snap_items = items[:200]
    all_q = mj.get("questions") or []
    questions = []
    for q in all_q[:80]:
        questions.append({
            "num": str(q.get("question_number") or ""),
            "text": q.get("question_text") or "",
            "wrong": q.get("wrong_answer") or "",
            "correct": q.get("correct_answer") or "",
            "steps": q.get("steps") or [],
            "analysis": q.get("analysis") or "",
            "takeaway": q.get("takeaway") or "",
            "src": q.get("_source_image") or "",
            "diagram": bool(q.get("_diagram_image")
                            or (q.get("_crop_image") and not q.get("_shot_image"))),
            "mode": ("红框" if q.get("_red_check") == "ok"
                     else ("截图" if q.get("_shot_image") else
                           ("整页(旧)" if q.get("_red_check") == "suspect" else ""))),
        })

    return jsonify({
        "date": date,
        "subject": base.get("subject", ""),
        "name": base.get("name", ""),
        "state": base.get("state", "todo"),
        "state_label": base.get("state_label", "未开始"),
        "next": base.get("next", ""),
        "pct": base.get("pct", 0),
        "reviewed_at": base.get("reviewed_at", ""),
        "images": {
            "total": len(snap),
            "done": sum(1 for x in items if x["state"] == "done"),
            "failed": sum(1 for x in items if x["state"] == "failed"),
            "running": sum(1 for x in items if x["state"] == "running"),
            "pending": sum(1 for x in items if x["state"] == "pending"),
            "skipped": sum(1 for x in items if x["state"] == "skipped"),
            "items": snap_items,
        },
        "mistakes": {
            "count": base.get("mistakes", 0),
            "shown": len(questions),
            "shot": sum(1 for q in all_q if q.get("_shot_image")),
            "redbox": sum(1 for q in all_q if q.get("_red_check") == "ok"),
            "suspect": sum(1 for q in all_q if q.get("_red_check") == "suspect"),
            "at": base.get("mistakes_at", ""),
            "json": base.get("mistakes_json", ""),
            "questions": questions,
        },
        "strays": [f.name for f in _stray_images(date)],
        "docs": _project_docs(date),
    })


@app.route("/qr.png")
def qr_png():
    # 公网隧道在跑 → 展示隧道二维码（带口令）；否则展示局域网二维码
    cands = []
    if _tunnel_url():
        cands.append(BASE / "_phone_icons" / "qr_tunnel.png")
    cands += [BASE / "_phone_icons" / "qr_latest.png", BASE / "手机收图_二维码.png"]
    for p in cands:
        if p.exists():
            return send_file(str(p), mimetype="image/png")
    return "无二维码", 404


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROJECT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}|重复错题)$")
NO_DATE_ACTIONS = {"repeat_scan", "repeat_practice", "open_archive", "open_repeat_report"}


def _open(path: Path, label: str = ""):
    """用系统默认程序打开文件/文件夹"""
    if not Path(path).exists():
        return None
    try:
        os.startfile(str(path))
    except OSError:
        return None
    return jsonify({"open": str(path), "label": label or Path(path).name})


@app.route("/api/run/<action>", methods=["POST"])
def api_run(action):
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or "").strip()
    try:
        count = max(1, min(30, int(data.get("count") or 5)))
    except (TypeError, ValueError):
        count = 5

    if action not in NO_DATE_ACTIONS and not PROJECT_RE.match(date):
        return jsonify({"error": "缺少有效日期"}), 400

    # ---------- 识别错题（统一入口：02_错题文件/<日期>/截图/ → 红框图/截图 自动判断）----------
    if action == "recognize":
        job = _spawn(["scripts/quick_mistakes.py", "--date", date], BASE)
        return jsonify({"job_id": job, "label": f"🔎 识别错题 → 错题集 {date}"})

    if action == "recognize_force":
        job = _spawn(["scripts/quick_mistakes.py", "--date", date, "--force"], BASE)
        return jsonify({"job_id": job, "label": f"🔄 全部重新识别 {date}"})

    if action == "identify":          # 兼容旧入口：现在 = 识别待处理的图
        job = _spawn(["scripts/quick_mistakes.py", "--date", date], BASE)
        return jsonify({"job_id": job, "label": f"🔎 识别错题 → 错题集 {date}"})

    if action == "retry_quick":
        job = _spawn(["scripts/quick_mistakes.py", "--date", date, "--retry"], BASE)
        return jsonify({"job_id": job, "label": f"🔁 重试失败的图 {date}"})

    # ---------- （可选）出题 / 全流程 ----------
    if action in ("pipeline", "pipeline_legacy"):
        job = _spawn(["scripts/pipeline.py", "--date", date, "--stage", "all",
                      "--count", str(count)], BASE)
        return jsonify({"job_id": job, "label": f"🚀 全流程（识别+出题） {date}"})

    if action == "practice":
        job = _spawn(["scripts/pipeline.py", "--date", date, "--stage", "practice",
                      "--count", str(count)], BASE)
        return jsonify({"job_id": job, "label": f"出题 ×{count} {date}"})

    if action == "rebuild":
        jp = _latest_path(MISTAKE_DIR / date / "文档", "错题数据_*.json")
        if not jp:
            return jsonify({"error": "还没有错题数据 JSON，先跑识别"}), 404
        job = _spawn(["scripts/pipeline.py", "--date", date, "--stage", "identify",
                      "--from-json", str(jp)], BASE)
        return jsonify({"job_id": job, "label": f"🔄 按JSON重建错题集 {date}"})

    # ---------- 人工审核状态 ----------
    if action in ("mark_reviewed", "unmark_reviewed"):
        f = _review_file(date)
        if action == "mark_reviewed":
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({
                "reviewed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "by": "用户", "note": "看板标记",
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            return jsonify({"ok": True, "label": f"✅ 已标记审核 {date}"})
        if f.exists():
            f.unlink()
        return jsonify({"ok": True, "label": f"↩ 已撤销审核 {date}"})

    # ---------- 重复错题 ----------
    if action == "repeat_scan":
        job = _spawn(["scripts/repeat_mistakes.py", "scan"], BASE)
        return jsonify({"job_id": job, "label": "♻️ 扫描重复错题"})

    if action == "repeat_practice":
        job = _spawn(["scripts/repeat_mistakes.py", "drill", "--count", str(count)], BASE)
        return jsonify({"job_id": job, "label": f"🎯 重复错题专项出题 ×{count}"})

    # ---------- 知识笔记 ----------
    if action == "knowledge":
        job = _spawn(["scripts/knowledge_notes.py", "--date", date], BASE)
        return jsonify({"job_id": job, "label": f"📚 知识笔记 {date}"})

    # ---------- 打开：文件 / 文件夹 ----------
    if action == "open_mistake_set":
        d = MISTAKE_DIR / date / "文档"
        for pat in ("错题集_*.docx", "错题集_*.md", "错题数据_*.docx"):
            p = _latest_path(d, pat)
            r = _open(p) if p else None
            if r is not None:
                return r
        return jsonify({"error": "还没有错题集，先去「② 识别」识别错题"}), 404

    if action == "open_mistake_json":
        p = _latest_path(MISTAKE_DIR / date / "文档", "错题数据_*.json")
        r = _open(p) if p else None
        return r if r is not None else (jsonify({"error": "还没有错题数据 JSON"}), 404)

    if action == "open_practice":
        d = PRACTICE_DIR / date
        p = (_latest_path(d, "练习题_*.docx") if d.is_dir() else None) or d
        r = _open(p)
        return r if r is not None else (jsonify({"error": "还没有练习题"}), 404)

    if action == "open_grade_dir":
        d = PRACTICE_DIR / date / "答题记录"
        r = _open(d)
        return r if r is not None else (jsonify({"error": "还没有批改记录"}), 404)

    if action == "open_archive":
        return _open(ARCHIVE_DIR / "学习档案.md") or \
            (jsonify({"error": "还没生成学习档案（先记录一次批改）"}), 404)

    if action == "open_repeat_report":
        p = _latest_path(ARCHIVE_DIR, "重复错题_*.md")
        return (_open(p) if p else None) or \
            (jsonify({"error": "还没有重复错题报告，先点「扫描」"}), 404)

    if action == "open_folder":
        targets = [
            (MISTAKE_DIR / date / "截图"),
            (MISTAKE_DIR / date / "文档"),
            (PRACTICE_DIR / date),
        ]
        for t in targets:
            r = _open(t)
            if r:
                return r
        return jsonify({"error": f"{date} 还没有任何文件夹"}), 404

    if action == "open_snap_dir":
        r = _open(MISTAKE_DIR / date / "截图")
        return r if r is not None else (jsonify({"error": "项目还没有截图文件夹"}), 404)

    if action == "open_doc_dir":
        r = _open(MISTAKE_DIR / date / "文档")
        return r if r is not None else (jsonify({"error": "项目还没有文档文件夹"}), 404)

    return jsonify({"error": "未知操作"}), 400


# ==================== 批改录入 ====================

@app.route("/api/practice/<path:date>")
def api_practice(date):
    """某日期/目录的最新一套练习题（供看板录入批改）"""
    if not PROJECT_RE.match(date):
        return jsonify({"error": "日期不合法"}), 400
    attempt = (request.args.get("attempt") or "").strip()
    attempts = G.list_attempts(date)
    if not attempts:
        return jsonify({"error": f"{date} 还没有练习题，先出题"}), 404
    qs = G.practice_questions(date, attempt)
    if not qs:
        return jsonify({"error": "答案文件读不出来"}), 500
    return jsonify({
        "date": date,
        "attempt": attempt or attempts[-1]["ts"],
        "attempts": [{"ts": a["ts"], "graded": a["graded"]} for a in attempts],
        "questions": qs,
    })


@app.route("/api/grade", methods=["POST"])
def api_grade():
    data = request.get_json(silent=True) or {}
    date = (data.get("date") or "").strip()
    if not PROJECT_RE.match(date):
        return jsonify({"error": "日期不合法"}), 400
    res = G.record(date, data.get("marks") or {}, attempt=(data.get("attempt") or ""),
                   note=(data.get("note") or "看板录入"), by="用户")
    if not res.get("ok"):
        return jsonify({"error": res.get("error", "记录失败")}), 400
    return jsonify({
        "ok": True, "attempt": res["attempt"], "total": res["total"],
        "correct": res["correct"], "score": res["score"],
        "wrong": [{"question": d["question"], "target": d["target"]} for d in res["wrong"]],
        "file": str(res["file"]),
    })


@app.route("/api/archive")
def api_archive():
    p = ARCHIVE_DIR / "学习档案.md"
    if not p.exists():
        G.rebuild_archive()
    try:
        return jsonify({"text": p.read_text(encoding="utf-8")})
    except OSError:
        return jsonify({"text": ""})


@app.route("/api/repeat_report")
def api_repeat_report():
    p = _latest_path(ARCHIVE_DIR, "重复错题_*.md")
    try:
        return jsonify({"text": p.read_text(encoding="utf-8") if p else "",
                        "file": str(p or "")})
    except OSError:
        return jsonify({"text": "", "file": ""})


@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    """从页面退出看板（无控制台窗口，页面里退出）"""
    # 只关本看板拉起的收图子进程；开机自启的收图服务继续跑
    _stop_spawned_collect()

    def _die():
        os._exit(0)

    threading.Timer(0.6, _die).start()
    return jsonify({"ok": True, "bye": True})


@app.route("/api/collect/<action>", methods=["POST"])
def api_collect(action):
    if action == "start":
        already = not _ensure_collect()
        return jsonify({"ok": True, "already": already,
                        "job_id": COLLECT.get("job_id")})

    if action == "stop":
        # 先结束子进程，再按端口兜底清理（兼容 bat / 开机自启启动的实例）
        job_id = COLLECT.get("job_id")
        if job_id:
            with JOBS_LOCK:
                j = JOBS.get(job_id)
                proc = j.get("proc") if j else None
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
        _kill_collect()
        COLLECT["job_id"] = None
        _ALIVE_CACHE.update(ts=0.0, alive=False)
        return jsonify({"ok": True})

    return jsonify({"error": "未知操作"}), 400


def _kill_collect():
    """结束收图服务进程（按端口找，只杀确认是本服务的 PID）"""
    for port in _COLLECT_PORTS:
        if not _is_phone_collect(port):
            continue          # 端口上是别的程序（IIS / 其它 dev server）→ 不碰
        try:
            r = subprocess.run(
                ["netstat", "-ano"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=10,
            )
            for line in (r.stdout or "").splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    pid = line.split()[-1]
                    if pid.isdigit():
                        subprocess.run(["taskkill", "/PID", pid, "/F"],
                                       capture_output=True, timeout=10)
        except Exception:
            pass


# ==================== 任务状态 ====================

@app.route("/api/job/<job_id>")
def api_job(job_id):
    with JOBS_LOCK:
        j = JOBS.get(job_id)
        if not j:
            return jsonify({"running": False, "lines": ["任务不存在"], "rc": -1})
        return jsonify({
            "running": j["running"],
            "lines": list(j["lines"]),
            "rc": j["rc"],
        })


# ==================== 启动 ====================

def pick_port(preferred) -> int:
    """按优先顺序找一个空闲端口（不用 SO_REUSEADDR，避免 Windows 双绑定）"""
    for p in preferred:
        if not port_in_use(p):
            return p
    return preferred[-1]


def port_in_use(port: int) -> bool:
    """探测端口是否被占用（用 connect，Windows 下 SO_REUSEADDR 绑不定不可靠）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="学习总控台")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    # 默认端口已被占用 → 说明看板已在运行，直接打开浏览器即可（双击快捷方式的场景）
    if not args.port and port_in_use(8765):
        if not args.no_browser:
            webbrowser.open("http://127.0.0.1:8765")
        return

    port = args.port or pick_port([8765, 8766, 8767, 8768, 8000])
    url = f"http://127.0.0.1:{port}"

    print()
    print("=" * 56)
    print("  📊 学习总控台（收图 + 重命名 + 一键处理 全在页面操作）")
    print("=" * 56)
    print(f"  浏览器打开: {url}")
    print("  退出方式：看板页面右下角「⏻ 退出」按钮")
    print("=" * 56)
    print()

    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    # 自动拉起收图服务（已在跑 / 开机自启的实例在跑就不重复启动）
    try:
        _ensure_collect()
    except Exception:
        pass

    # 错题截图 → 错题集 的后台 worker
    _start_quick_worker()

    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
