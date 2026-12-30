# -*- coding: utf-8 -*-
"""
✂️ 错题识别 → 错题集（quick_mistakes）
======================================================================
唯一识别入口：所有图片都落在 `02_错题文件/<日期>/截图/`，本模块**自动判断**每张图怎么识
（看板/手机都不用选模式）：

  · 横版 / 长条（宽高比 >= 1.3）              → 错题截图：整张识别（一张 = 一~多道题）
  · 竖版 + 红笔圈出错题（有红框，红占比 >= 0.1%）→ 整页试卷：逐个红框裁剪识别（只认圈住的）
  · 竖版但没有红框                           → 报错退回（无效图片，提示用户圈红笔或裁成截图）

识别结果**增量并入**该日期最新的 `错题数据_*.json`，再重写错题集 / 错题数据文档：
  02_错题文件/<日期>/文档/错题集_<ts>.docx/.md     （重做练习：只题干，不含答案）
  02_错题文件/<日期>/文档/错题数据_<ts>.docx/.md   （含答案+解析）
  02_错题文件/<日期>/文档/错题数据_<ts>.json      （结构化，可手改后重建）

入库来源（都进 截图/，统一自动识别）：
  1) 手机扫码上传（拍照 / 相册多选）
  2) 看板「上传图片」按钮（可多选）/ 导入文件夹接口

状态文件：`02_错题文件/<日期>/截图/_quick_state.json`
  {"文件名": {"state": "done|running|failed", "mode": "shot|redbox",
              "questions": 1, "nums": [3], "title": "…",
              "doc": "错题数据_20261228_1140.json",
              "at": "2026-12-28 11:40:01", "ts": 1798000000.0, "error": ""}}

用法（CLI）:
  python scripts/quick_mistakes.py                       # 处理所有待识别图片
  python scripts/quick_mistakes.py --date 2026-12-28     # 只处理某一天
  python scripts/quick_mistakes.py --date 2026-12-28 --force   # 该日全部重新识别（按来源图替换旧题）
  python scripts/quick_mistakes.py --import "D:/错题图"   # 导入文件夹并识别
  python scripts/quick_mistakes.py --import "D:/错题图" --date 2026-12-28
  python scripts/quick_mistakes.py --status              # 看状态
  python scripts/quick_mistakes.py --retry               # 失败的重跑
  python scripts/quick_mistakes.py --watch               # 常驻监视（1.5s 轮询）
"""

import os
import re
import sys
import json
import time
import shutil
import hashlib
import argparse
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

MISTAKE_DIR = BASE / "02_错题文件"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
STATE_NAME = "_quick_state.json"
IMPORT_PREFIX = "导入错题"
PAGE_PREFIX = "整页"            # 整页红框图（逐红框识别）
SHOT_PREFIXES = ("手机拍摄_", "导入错题_", "错题_", "截图_")
REDBOX_PREFIXES = ("手机扫描_", "整页", "红框")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LOCK_FILE = BASE / "_quick_mistakes.lock"
REQ_FILE = BASE / "_quick_requests.json"
MAX_IMPORT = 300
TEXT_FIELDS = ("question_text", "wrong_answer", "correct_answer",
               "analysis", "takeaway", "diagram_caption")


# ===== AI 提示词：单张裁好的错题截图 =====

PROMPT_SHOT = r"""你是一位经验丰富的中学老师。用户给你一张**已经裁切好的错题截图**（一张图通常就是一道题）。

请把这道题整理成错题本条目。

严格规则：
1. **逐字抄写题干**，一个字都不能漏。特别注意容易看错的字：「负」「不」「非」「≠」「≤」「≥」
   以及上下标、分数、括号层级、单位。题号（如「10(2)」）有就原样抄，没有就填空字符串。
2. 数学用 LaTeX：行内 $...$，分式 \frac{}{}，花括号 \left\{ \right\}。
3. 图里有学生手写答案就照抄到 wrong_answer；没有手写就填「不会做」。
4. **正确答案必须自己重新算一遍并验算**，再填 correct_answer。
5. steps 给解题步骤（每步一句，含关键运算）；analysis 说清错因；takeaway 一句话重点思路/口诀。
6. 数字要逐位核对，这些极易看错：`11` vs `19`、`1` vs `7`、`6` vs `8`、`3` vs `5`、`2` vs `12`。
7. 如果这张图里其实有多道题（按题号分开），就拆成多个元素分别输出。
8. **配图（重要）**：这题如果有图（几何图 / 数轴 / 函数图像 / 表格 / 统计图 / 线段图 等非纯文字内容），
   - `has_diagram` = true，并必须给出 `crop_diagram` 坐标；
   - 坐标归一化 0~1（相对**这张截图**，左上 x1,y1，右下 x2,y2）：
     · `crop` = 整道题的包围盒（题干 + 作答区 + 图，如果有）
     · `crop_diagram` = **只框图形/表格本身**（含图形旁的尺寸标注），**绝对不要**把题干文字框进去
     · 框要大一点，把图四周的空白也包含进去；没有图就填 null
9. **题干不要重复配图内容**：如果题干里有成段复述配图/表格内容（例如把表格各行各列写成文字、
   把图上多个数字标注写成文字），那一段不要抄进 question_text，改成「（见下表）」/「（见下图）」；
   图上的条件（如「CD 在 AB 右侧」「点 M 表示 -6」）仍要照抄。其余文字一字不漏。

严格只输出如下 JSON（不要输出别的文字）：
```json
{
  "wrong_questions": [
    {
      "question_number": "",
      "question_text": "",
      "wrong_answer": "",
      "correct_answer": "",
      "steps": ["", ""],
      "analysis": "",
      "takeaway": "",
      "has_diagram": false,
      "crop": {"x1": 0.05, "y1": 0.05, "x2": 0.95, "y2": 0.95},
      "crop_diagram": null
    }
  ]
}
```
只输出 JSON。"""


# ===== 基础路径 / 状态 =====

def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def shot_dir(date: str) -> Path:
    return MISTAKE_DIR / date / "截图"


def docs_dir(date: str) -> Path:
    return MISTAKE_DIR / date / "文档"


def state_path(date: str) -> Path:
    return shot_dir(date) / STATE_NAME


def is_image(p: Path) -> bool:
    return (p.is_file() and p.suffix.lower() in IMAGE_EXTS
            and not p.name.startswith(("_", ".", "~")))


def load_state(date: str) -> dict:
    p = state_path(date)
    try:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_state(date: str, st: dict) -> None:
    """原子写状态文件（Windows 上可能撞到读者共享冲突 → 重试几次，失败要出声）"""
    p = state_path(date)
    tmp = p.with_suffix(".tmp")
    for attempt in range(4):
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, p)
            return
        except OSError as e:
            if attempt == 3:
                print(f"  ⚠️ 状态文件写入失败（{p.name}）: {e}")
                return
            time.sleep(0.06)


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pending_images(date: str, retry_failed: bool = False, force: bool = False,
                   min_age: float = 0.0) -> list:
    """该日期还没识别的图（state 里没有 / 崩掉的 running / 明确要求重试的 failed）

    force=True：忽略已识别状态，全部图重跑（配合 --force 用）
    min_age>0：刚写进来的文件先等它写完（后台自动扫描用；手动识别/导入用 0）
    """
    d = shot_dir(date)
    if not d.is_dir():
        return []
    st = load_state(date)
    now = time.time()
    out = []
    for f in sorted(d.iterdir()):
        if not is_image(f):
            continue
        if min_age:
            try:
                if now - f.stat().st_mtime < min_age:
                    continue          # 正在拷进来的文件，下一轮再扫
            except OSError:
                continue
        if force:
            out.append(f)
            continue
        e = st.get(f.name) or {}
        state = e.get("state")
        if state == "done":
            continue
        if state == "running" and now - float(e.get("ts") or 0) < 600:
            continue                      # 另一个线程正在识别
        if state == "failed" and not retry_failed:
            continue
        out.append(f)
    return out


def all_dates() -> list:
    if not MISTAKE_DIR.is_dir():
        return []
    ds = [x.name for x in MISTAKE_DIR.iterdir()
          if x.is_dir() and DATE_RE.match(x.name) and (x / "截图").is_dir()]
    return sorted(ds, reverse=True)


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _load_requests() -> list:
    try:
        if REQ_FILE.exists():
            data = json.loads(REQ_FILE.read_text(encoding="utf-8"))
            return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _save_requests(dates) -> None:
    """原子写（避免和 worker / 看板互相覆盖成半写文件）"""
    try:
        cur = [str(d) for d in dates if DATE_RE.match(str(d))]
        tmp = REQ_FILE.with_suffix(".tmp")
        for attempt in range(3):
            try:
                tmp.write_text(json.dumps(cur[-20:], ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, REQ_FILE)
                return
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except OSError:
        pass


def request_dates(dates) -> None:
    """登记「请处理这些日期」（非今天的日期，worker 下一步会扫）"""
    cur = _load_requests()
    for d in dates:
        d = str(d).strip()
        if DATE_RE.match(d) and d not in cur:
            cur.append(d)
    _save_requests(cur)


# ===== 跨进程锁 =====

_RUN_LOCK = threading.Lock()


@contextmanager
def _file_lock(path: Path, stale: float = 420.0):
    """跈进程互斥锁。Windows 用 msvcrt.locking：进程死掉由操作系统自动释放，
    不会留「死锁文件」把后面的识别卡住。其他平台回退到 O_EXCL 锁文件。"""
    fh = None
    got = False
    if os.name == "nt":
        try:
            import msvcrt
            path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(path, "a+b")
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                got = True
            except OSError:
                got = False
        except Exception:
            got = False
        try:
            yield got
        finally:
            if fh is not None:
                if got:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except Exception:
                        pass
                try:
                    fh.close()
                except Exception:
                    pass
        return

    fd = None
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            os.write(fd, str(os.getpid()).encode())
        except OSError:
            pass
        got = True
    except FileExistsError:
        got = False
        try:
            if time.time() - path.stat().st_mtime > stale:
                path.unlink()
        except OSError:
            pass
    try:
        yield got
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                path.unlink()
            except OSError:
                pass


# ===== 单张截图 → 题目 =====

def _attach_shot_image(img: Path, date: str) -> str:
    """把裁好的截图当作「题目原图」复制进 文档/插图/，返回 md 里的相对路径"""
    try:
        out_dir = docs_dir(date) / "插图"
        out_dir.mkdir(parents=True, exist_ok=True)
        name = f"{img.stem}_原题{img.suffix.lower()}"
        dst = out_dir / name
        if not dst.exists() or dst.stat().st_size != img.stat().st_size:
            shutil.copy2(img, dst)
        return f"插图/{name}"
    except OSError:
        return ""


SHOT_RETRY_HINT = (
    "\n\n【重试】上一次没有成功读出题目。请重新仔细看图："
    "图里出现的题都是错题；如果有多道题按题号拆开分别输出；"
    "严格只输出要求的 JSON，wrong_questions 数组至少有一项。")


def _diagram_redraw(client, model, dgr: str, ill_dir: Path, question_text: str = ""):
    """配图：优先「参考原图重绘成 SVG」；画不了/自检不过就退回试卷还原的裁剪图

    dgr = "插图/xxx_图.png"（已做过试卷还原的裁剪图）
    返回 (最终要用的图, 重绘图 or "")
    """
    try:
        import diagram_redraw as DR
        src = ill_dir.parent / dgr
        out = src.with_name(src.stem + "_重绘.png")
        if not out.exists():
            DR.redraw_file(src, out, client=client, model=model, question_text=question_text)
        rel = f"插图/{out.name}"
        return rel, rel
    except Exception:
        return dgr, ""


def analyze_shot(client, model, img: Path, date: str) -> list:
    """一张裁好的截图 → 题目列表（一般是 1 条；整页截图会拆成多条）

    有配图的题（几何图/数轴/表格…）会按 AI 给的 crop_diagram 单独裁一张
    → `_diagram_image`，印到「错题集（重做卷）」里；整张截图（含手写答案）不印。

    2026-12-29：读出 0 道题/调用报错时自动重试一次（带纠偏提示）
    """
    import pipeline as PL

    qs = []
    for attempt in range(2):
        prompt = PROMPT_SHOT + (SHOT_RETRY_HINT if attempt else "")
        try:
            qs = PL._analyze_one_image(client, model, img, prompt)
        except Exception:
            qs = []
            if attempt == 0:
                time.sleep(3)
                continue
        if qs:
            break
    if not qs:
        raise RuntimeError("没从图里读出题目（已自动重试 1 次）")
    out = []
    ill_dir = docs_dir(date) / "插图"
    for i, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            continue
        if not str(q.get("question_text") or "").strip():
            continue
        q = PL.normalize_question(q, text_fields=TEXT_FIELDS, list_fields=("steps",))
        q["_source_image"] = img.name
        q["_red_check"] = "shot"          # 截图直入，不是红框识别的
        q["_shot_image"] = True           # 整张截图不印到重做卷（会漏答案）
        rel = _attach_shot_image(img, date)
        if rel:
            q["_crop_image"] = rel
        # 配图单独裁剪（只裁图形本身）
        try:
            dgr = PL.crop_question(img, q, ill_dir, img.stem, i)
        except Exception:
            dgr = ""
        if dgr:
            q["_diagram_image"] = dgr
            q["_diagram_restored"] = dgr
            used, rd = _diagram_redraw(client, model, dgr, ill_dir,
                                       question_text=q.get("question_text") or "")
            q["_diagram_image"] = used
            if rd:
                q["_diagram_redraw"] = rd
        out.append(q)
    return out


def _detect_red_boxes(img: Path) -> list:
    """这张图上有几个红框（整页试卷红笔圈出的错题）；没框返回 []"""
    try:
        import pipeline as PL
        return PL._red_regions(img) or []
    except Exception:
        return []


def _strict_red_pct(img: Path) -> float:
    """全图“真·红笔”像素占比（%）：红得够正、够深才算（排除屏幕/彩色杂色）"""
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(img).convert("RGB")
        im.thumbnail((600, 600))
        a = np.asarray(im).astype(int)
        r, g, b = a[..., 0], a[..., 1], a[..., 2]
        mask = (r > 130) & (r - g > 60) & (r - b > 60)
        return float(mask.mean()) * 100
    except Exception:
        return 0.0


def _auto_mode(img: Path):
    """后台自动判断这张图该怎么识 → (mode, reason)

    两类有效图片：
      A. 错题截图（裁好的单题/多题，通常横版或长条）→ shot：整张识别
      B. 整页试卷 + 红笔圈出错题（竖版）          → redbox：逐红框裁剪识别

    判定规则（基于真实样本校准）：
      1) 宽高比 ≥ 1.3（横版 / 长条）        → shot（截图）
      2) 竖版 + 有红框 + 红笔像素占比 ≥ 0.10% → redbox（红框整页）
      3) 竖版且无红框                      → 报错（不符合有效图片：整页必须圈红框）

    文件名前缀 `整页_ / 手机扫描_ / 红框_` 仍然优先（强制 redbox）。
    """
    from PIL import Image

    if img.name.startswith(REDBOX_PREFIXES):
        return "redbox", "文件名指定整页"

    try:
        with Image.open(img) as im:
            w, h = im.size
    except Exception as e:
        raise RuntimeError(f"图片读不开: {e}")

    ar = w / max(1, h)
    if ar >= 1.3:
        return "shot", "横版截图"

    boxes = _detect_red_boxes(img)
    red = _strict_red_pct(img)
    if boxes and red >= 0.10:
        return "redbox", "竖版 + 红框"
    # 竖版但没有红框：也当「错题截图」整张识别
    # （放到错题文件夹里的图 = 错题；整页截图/拍照的多道题 PROMPT_SHOT 会按题号拆开）
    return "shot", "竖版截图（无红框）"


def analyze_image(client, model, img: Path, date: str = "") -> tuple:
    """统一识别一张图 → (questions, mode)

    后台自动判断（_auto_mode）：
      · 横版/长条 → shot：整张当错题截图识别
      · 竖版+红框 → redbox：逐红框裁剪识别（只认圈住的）
      · 竖版没红框 → 报错（告诉用户传什么图才有效）
    """
    import pipeline as PL

    if not date:
        try:
            date = img.parent.parent.name
        except Exception:
            date = _today()

    mode, reason = _auto_mode(img)
    if mode == "shot":
        return analyze_shot(client, model, img, date), "shot"

    boxes = _detect_red_boxes(img)
    if not boxes:
        raise RuntimeError("整页图里没检测到红框：请用红笔圈出错题")

    out = []
    ill_dir = docs_dir(date) / "插图"
    region_dir = BASE / "_regions_tmp" / f"{date}_{img.stem}"
    try:
        region_dir.mkdir(parents=True, exist_ok=True)
        for ri, box in enumerate(boxes, 1):
            try:
                rp = PL.crop_region(img, box, region_dir / f"r{ri:02d}.jpg")
            except Exception:
                continue
            try:
                qs = PL._analyze_one_image(client, model, rp, PL.PROMPT_REGION)
            except Exception:
                qs = []
            seen = set()
            for qi, q in enumerate(qs, 1):
                if not isinstance(q, dict):
                    continue
                if not str(q.get("question_text") or "").strip():
                    continue
                key = (str(q.get("question_number", "")).strip(),
                       (q.get("question_text") or "")[:40])
                if key in seen:
                    continue
                seen.add(key)
                try:
                    ratio = PL._red_ratio(rp, q.get("crop") or {})
                except Exception:
                    ratio = 1.0
                if 0 <= ratio < PL.RED_KEEP_MIN:
                    continue          # 题目区域里几乎没有红色 → 没被圈住
                q = PL.normalize_question(q, text_fields=TEXT_FIELDS, list_fields=("steps",))
                q["_source_image"] = img.name
                q["_region"] = ri
                q["_red_ratio"] = round(ratio, 3)
                q["_red_check"] = "ok"
                q["_shot_image"] = False
                rel = PL.crop_question(rp, q, ill_dir, img.stem, ri * 100 + qi, mode="region")
                if rel:
                    q["_crop_image"] = rel
                    q["_diagram_restored"] = rel
                    used, rd = _diagram_redraw(client, model, rel, ill_dir,
                                               question_text=q.get("question_text") or "")
                    q["_diagram_image"] = used
                    if rd:
                        q["_diagram_redraw"] = rd
                out.append(q)
    finally:
        shutil.rmtree(region_dir, ignore_errors=True)

    if not out:
        raise RuntimeError("红框里没识别出题目（图片不清晰，或框里不是题）")
    return out, "redbox"


# ===== 并入 + 落盘 =====

def latest_questions_json(date: str):
    d = docs_dir(date)
    if not d.is_dir():
        return None
    files = sorted(d.glob("错题数据_*.json"))
    return files[-1] if files else None


def load_latest_questions(date: str, strict: bool = False) -> list:
    """读该日期最新的错题列表。

    strict=True 时：文件存在但读不了/格式不对 → 抛异常（调用方绝不能当成“空”去覆盖写，
    否则会把已有错题集清空）。
    """
    p = latest_questions_json(date)
    if not p:
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        if strict:
            raise RuntimeError(f"读取最新错题 JSON 失败（{p.name}）: {e}")
        return []
    qs = data.get("questions") if isinstance(data, dict) else data
    if not isinstance(qs, list):
        if strict:
            raise RuntimeError(f"最新错题 JSON 格式异常: {p.name}")
        return []
    return qs


def _review_file(date: str) -> Path:
    return MISTAKE_DIR / date / "审核状态.json"


def _invalidate_review(date: str) -> None:
    """内容变了（新题进来 / 重新识别）→ 撤销「已审核」，让项目回到待审核"""
    f = _review_file(date)
    try:
        if f.exists():
            f.unlink()
    except OSError:
        pass


def merge_and_write(date: str, new_items: list, replace_sources=None) -> dict:
    """已有的错题（含用户手工改过的） + 新识别的 → 去重 → 重写文档

    replace_sources：这些来源图的旧题先剔除（用于「全部重新识别」，
                     其他来源的题（含手工改过）原样保留）。
    """
    import pipeline as PL

    existing = load_latest_questions(date, strict=True)
    keep = list(existing)
    if replace_sources:
        rs = set(str(x) for x in replace_sources)
        keep = [q for q in keep if str(q.get("_source_image") or "") not in rs]
    merged = PL.dedupe_mistakes(keep + list(new_items))
    try:
        merged = PL.apply_corrections(merged, date)
    except Exception as e:
        print(f"    ⚠️ 应用更正文件失败: {e}")
    # 有新题进来 / 重新识别过 → 之前的「已审核」不再算数，回到待审核
    if replace_sources or len(merged) > len(keep):
        was_reviewed = _review_file(date).exists()
        _invalidate_review(date)
        if was_reviewed:
            print("    ↩ 错题集内容有更新 → 已撤销「已审核」，请重新审核")
    # 用秒级时间戳：同一分钟内多次合并不会覆盖用户正在改的 JSON
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = PL.write_mistake_docs(merged, docs_dir(date), ts)
    return {
        "json": out["json"], "set_md": out["set_md"], "set_docx": out["set_docx"],
        "data_md": out["data_md"], "data_docx": out["data_docx"],
        "added": max(0, len(merged) - len(keep)),
        "total": len(merged), "questions": merged,
    }


def _title(q: dict) -> str:
    s = re.sub(r"\s+", " ", str(q.get("question_text") or "")).strip()
    return s[:58]


_MAX_WORKERS = 3          # 并发识别张数（视觉模型延迟占大头，3 张并行）
_FLUSH_EVERY = 3          # 每识完 3 张就把结果写进错题集，不用等整批跑完
_FLUSH_SECONDS = 30       # 或者距上次写入超过 30 秒也写一次


def _src_nums(questions) -> dict:
    """{来源图名: [题号, ...]}（按合并后的完整列表重算，更正删题会让题号前移）"""
    by_src = {}
    for i, q in enumerate(questions):
        src = q.get("_source_image")
        if src:
            by_src.setdefault(src, []).append(i + 1)
    return by_src


def _process_date(date: str, retry_failed: bool = False, force: bool = False,
                  min_age: float = 0.0) -> dict:
    """识别某天待处理的图 → 并入错题集。

    2026-12-29 改进（之前一次传很多张会“卡在识别中”）：
      · **并发识别**：默认 3 张一起跑（以前逐张串行，一张 20~60 秒）
      · **增量落盘**：每识完 3 张（或距上次写入 30 秒）就写一次错题集，
        图立刻变 done + 显示题号；以前要等整批跑完才写，图多时要等十几分钟
    """
    import time as _t
    from concurrent.futures import ThreadPoolExecutor, as_completed

    imgs = pending_images(date, retry_failed=retry_failed, force=force, min_age=min_age)
    if not imgs:
        return {}

    force_names = [f.name for f in imgs] if force else []
    st = load_state(date)
    now = _t.time()
    for f in imgs:
        st[f.name] = {"state": "running", "stage": "queued", "ts": now, "at": _now_str()}
    save_state(date, st)

    try:
        from llm_provider import make_client, get_model
    except Exception as e:
        for f in imgs:
            st[f.name] = {"state": "failed", "ts": _t.time(), "at": _now_str(),
                          "error": f"AI 模块不可用: {e}"}
        save_state(date, st)
        return {"date": date, "added": 0, "failed": len(imgs), "error": str(e)}

    try:
        client = make_client()
        model = get_model(vision=True)
    except Exception as e:
        for f in imgs:
            st[f.name] = {"state": "failed", "ts": _t.time(), "at": _now_str(),
                          "error": f"AI 未配置: {e}"}
        save_state(date, st)
        return {"date": date, "added": 0, "failed": len(imgs), "error": str(e)}

    # 同内容的图（重复上传/导入）→ 直接复用已识别结果，不再花 token
    hashes = {}                      # md5 -> (文件名, state 条目)
    for name, e in st.items():
        if isinstance(e, dict) and e.get("state") == "done" and not e.get("duplicate"):
            fp = shot_dir(date) / name
            if fp.exists():
                try:
                    hashes[_md5(fp)] = (name, e)
                except OSError:
                    pass

    to_run, dup = [], 0
    pending_imgs = []                # 待落盘（写进文档）的图名
    for f in imgs:
        try:
            h = _md5(f)
        except OSError:
            h = ""
        src = hashes.get(h) if h else None
        if src is not None:
            dup += 1
            st[f.name] = {"state": "running", "stage": "merge", "duplicate": True,
                          "dup_of": src[0], "ts": _t.time(), "at": _now_str(),
                          "questions": src[1].get("questions", 0),
                          "title": src[1].get("title", ""),
                          "nums": [], "doc": "", "error": ""}
            pending_imgs.append(f.name)
        else:
            to_run.append(f)
            if h:
                hashes[h] = (f.name, {})     # 占位：同批里的同内容图别再送 AI
    save_state(date, st)

    new_items, failed = [], 0
    last_flush = _t.time()
    totals = {"added": 0, "total": 0, "doc": ""}

    def flush():
        """把这一批已识别的题写进错题集，并把对应的图标 done（带题号）"""
        nonlocal new_items, pending_imgs, last_flush, force_names, totals
        if not pending_imgs:
            new_items = []
            return
        if new_items:
            try:
                m = merge_and_write(date, new_items, replace_sources=force_names or None)
            except Exception as e:
                for nm in pending_imgs:
                    st[nm] = {"state": "failed", "ts": _t.time(), "at": _now_str(),
                              "error": f"并入错题集失败: {type(e).__name__}: {str(e)[:160]}"}
                save_state(date, st)
                new_items, pending_imgs = [], []
                last_flush = _t.time()
                return
            force_names = []                   # 「替换旧题」只在第一次落盘时做
            merged = m["questions"]
            doc_name = Path(m["json"]).name
            by_src = _src_nums(merged)
            for nm in pending_imgs:
                e = st.get(nm) or {}
                e["state"] = "done"
                e.pop("stage", None)
                e["ts"] = _t.time()
                if e.get("duplicate"):
                    e["nums"] = by_src.get(e.get("dup_of") or "", [])
                else:
                    e["nums"] = by_src.get(nm, [])
                    e["dup_text"] = not e["nums"]
                e["doc"] = doc_name
                st[nm] = e
            totals["added"] += m["added"]
            totals["total"] = m["total"]
            totals["doc"] = str(m["json"])
        else:
            # 只有重复图（没有新题要写）→ 从现有文档回填题号
            latest = latest_questions_json(date)
            merged = load_latest_questions(date) if latest else []
            doc_name = latest.name if latest else ""
            by_src = _src_nums(merged)
            for nm in pending_imgs:
                e = st.get(nm) or {}
                e["state"] = "done"
                e.pop("stage", None)
                e["ts"] = _t.time()
                if e.get("duplicate"):
                    e["nums"] = by_src.get(e.get("dup_of") or "", [])
                else:
                    e["nums"] = []
                    e.setdefault("dup_text", False)
                e["doc"] = doc_name
                st[nm] = e
        save_state(date, st)
        new_items, pending_imgs = [], []
        last_flush = _t.time()

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as ex:
        futs = {ex.submit(analyze_image, client, model, f, date): f for f in to_run}
        for ft in as_completed(futs):
            f = futs[ft]
            try:
                qs, mode = ft.result()
                if not qs:
                    raise RuntimeError("没从图里读出题目")
                new_items.extend(qs)
                st[f.name] = {"state": "running", "stage": "merge", "mode": mode,
                              "ts": _t.time(), "at": _now_str(),
                              "questions": len(qs), "title": _title(qs[0]),
                              "nums": [], "doc": "", "error": ""}
                pending_imgs.append(f.name)
            except Exception as e:
                failed += 1
                st[f.name] = {"state": "failed", "ts": _t.time(), "at": _now_str(),
                              "error": f"{type(e).__name__}: {str(e)[:180]}"}
            save_state(date, st)
            if len(pending_imgs) >= _FLUSH_EVERY or (_t.time() - last_flush >= _FLUSH_SECONDS and pending_imgs):
                flush()
    flush()

    return {"date": date, "added": totals.get("added", 0),
            "total": totals.get("total", 0) or len(load_latest_questions(date)),
            "failed": failed, "dup": dup,
            "doc": totals.get("doc", "") or str(latest_questions_json(date) or ""),
            "images": len(imgs)}


def process_pending(dates=None, retry_failed=False, include_all=False, force=False,
                    min_age: float = 0.0) -> dict:
    """识别待处理图片 → 并入错题集。

    dates=None 时只扫：**今天** + 别人登记过的日期（_quick_requests.json）。
    绝不会自己去扫历史日期的旧图（那些早就在旧流程里处理过了）。
    include_all=True 才扫全部日期（仅 CLI --all 用）。
    force=True：这些日期的图全部重新识别（按来源图替换旧题）。
    """
    if not _RUN_LOCK.acquire(blocking=False):
        return {}
    try:
        with _file_lock(LOCK_FILE) as got:
            if not got:
                return {}
            reqs = _load_requests()
            if dates is not None:
                targets = list(dates)
            elif include_all:
                targets = all_dates()
                reqs = []
            else:
                targets = [_today()] + [d for d in reqs if d != _today()]
            res, finished = {}, []
            for date in targets:
                if not DATE_RE.match(str(date)):
                    continue
                r = _process_date(date, retry_failed=retry_failed, force=force, min_age=min_age)
                if r:
                    finished.append(date)
                    res[date] = r
                    print(f"  ✂️ {date}: 识别 {r.get('images', 0)} 张 → "
                          f"新增 {r.get('added', 0)} 道，累计 {r.get('total', 0)} 道"
                          + (f"，失败 {r.get('failed')} 张" if r.get("failed") else ""))
            # 登记过的日期：收尾时重新读当前文件（别人可能又加了），
            # 只减掉本轮处理完且确实没待识别的日期
            if dates is None and not include_all and reqs:
                cur = _load_requests()
                keep = [d for d in cur
                        if d not in finished or bool(pending_images(d))]
                if keep != cur:
                    _save_requests(keep)
            return res
    finally:
        _RUN_LOCK.release()


# ===== 从电脑导入错题图：多选图片文件 / 整个文件夹 =====

def _dest_state(date: str, mode: str = "snap"):
    """准备目标目录，返回 (目录, 已有图片 md5 集合, 下一个导入序号)"""
    dest = shot_dir(date)
    dest.mkdir(parents=True, exist_ok=True)
    prefix = PAGE_PREFIX if mode == "page" else IMPORT_PREFIX
    have = set()
    next_no = 1
    for f in dest.iterdir():
        if not f.is_file():
            continue
        if is_image(f):
            try:
                have.add(_md5(f))
            except OSError:
                pass
        m = re.search(r"_(\d+)$", f.stem)
        if f.name.startswith(prefix) and m:
            next_no = max(next_no, int(m.group(1)) + 1)
    return dest, have, next_no


def _place_import(dest: Path, have: set, next_no: int, ext: str, digest: str, write_part,
                  mode: str = "snap"):
    """写一张图进 dest。返回 (文件名 or None, 新 next_no)。内容重复→None

    write_part(part_path) 负责把内容写到临时名（_tmp_...part，worker 不会当图片読），
    成功后再 os.replace 到正式名 → 不会让 worker 读到半张图。
    """
    if digest in have:
        return None, next_no
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = PAGE_PREFIX if mode == "page" else IMPORT_PREFIX
    name = f"{prefix}_{ts}_{next_no:02d}{ext}"
    part = dest / ("_tmp_" + name + ".part")
    try:
        write_part(part)
        os.replace(part, dest / name)
        have.add(digest)
        return name, next_no + 1
    except OSError:
        try:
            part.unlink()
        except OSError:
            pass
        return None, next_no


def import_files(files, date: str, mode: str = "snap") -> dict:
    """把选中的图片文件（可多选，直接给路径列表）复制进 02_错题文件/<日期>/截图/

    mode='page' → 前缀 整页（红框识别）；mode='snap' → 前缀 导入错题（整张识别）
    """
    if not DATE_RE.match(str(date)):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    srcs = []
    for f in files:
        p = Path(str(f).strip().strip('"').strip("'")).expanduser()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
            srcs.append(p)
    if not srcs:
        raise ValueError("没有可导入的图片文件（支持 jpg/jpeg/png/webp/bmp）")

    dest, have, next_no = _dest_state(date, mode)
    copied, skipped = [], []
    for src in srcs:
        try:
            h = _md5(src)
        except OSError:
            skipped.append(src.name)
            continue
        name, next_no = _place_import(
            dest, have, next_no, src.suffix.lower(), h,
            lambda part, s=src: shutil.copy2(s, part), mode=mode)
        if name:
            copied.append(name)
        else:
            skipped.append(src.name)
    return {"date": date, "copied": copied, "skipped": skipped, "scanned": len(srcs)}


def import_bytes(items, date: str, mode: str = "snap") -> dict:
    """浏览器多选上传进来的图（items = [(原文件名, bytes)]）→ 落盘到 截图/"""
    if not DATE_RE.match(str(date)):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    dest, have, next_no = _dest_state(date, mode)
    copied, skipped = [], []
    n = 0
    for fname, data in items:
        if not data:
            continue
        n += 1
        ext = Path(str(fname or "")).suffix.lower()
        if ext not in IMAGE_EXTS:
            skipped.append(str(fname))        # 非图片扩展名直接丢
            continue
        try:                                   # 只读图片头部，确认真的是图
            import io
            from PIL import Image
            with Image.open(io.BytesIO(data)) as im:
                im.size
        except Exception:
            skipped.append(str(fname))
            continue
        h = hashlib.md5(data).hexdigest()
        name, next_no = _place_import(
            dest, have, next_no, ext, h, lambda part, d=data: part.write_bytes(d), mode=mode)
        if name:
            copied.append(name)
        else:
            skipped.append(str(fname))
    return {"date": date, "copied": copied, "skipped": skipped, "scanned": n}


def import_folder(folder: str, date: str, mode: str = "snap") -> dict:
    """把某个文件夹里的图片（含子目录）复制进 02_错题文件/<日期>/截图/"""
    src = Path(str(folder).strip().strip('"').strip("'")).expanduser()
    if not DATE_RE.match(str(date)):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    if not src.is_dir():
        raise ValueError(f"不是有效文件夹: {folder}")

    files = [p for p in sorted(src.rglob("*")) if is_image(p)][:MAX_IMPORT]
    if not files:
        return {"date": date, "folder": str(src), "copied": [], "skipped": [],
                "scanned": 0}
    res = import_files(files, date, mode=mode)
    res["folder"] = str(src)
    return res


# ===== 常驻 worker（跑在手机收图服务里）=====

_WAKE = threading.Event()
_WORKER = None
_WORKER_LOCK = threading.Lock()


def kick() -> None:
    """叫醒 worker 立刻扫一遍（不用等轮询）"""
    _WAKE.set()


def start_worker(poll: float = 1.5):
    """确保后台 worker 在跑（幂等）。worker 是 daemon 线程。"""
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER is not None and _WORKER.is_alive():
            return _WORKER

        def _run():
            try:
                process_pending(min_age=1.2)
            except Exception as e:
                print(f"  ⚠️ quick worker 首次扫描失败: {type(e).__name__}: {e}")
            while True:
                _WAKE.wait(poll)
                _WAKE.clear()
                try:
                    process_pending(min_age=1.2)
                except Exception as e:
                    print(f"  ⚠️ quick worker: {type(e).__name__}: {e}")

        _WORKER = threading.Thread(target=_run, name="quick-mistakes", daemon=True)
        _WORKER.start()
        return _WORKER


# ===== CLI =====

def _print_status(dates) -> None:
    for date in (dates or all_dates()):
        st = load_state(date)
        imgs = [f for f in shot_dir(date).iterdir() if is_image(f)] if shot_dir(date).is_dir() else []
        done = sum(1 for v in st.values() if isinstance(v, dict) and v.get("state") == "done")
        failed = sum(1 for v in st.values() if isinstance(v, dict) and v.get("state") == "failed")
        pend = len(pending_images(date))
        print(f"  {date}: 图 {len(imgs)} 张 | 已识别 {done} | 待识别 {pend} | 失败 {failed}")
        for name, v in sorted(st.items()):
            if not isinstance(v, dict):
                continue
            mark = {"done": "✅", "failed": "❌", "running": "…"}.get(v.get("state", ""), "·")
            extra = (f"第{v.get('nums')}题 · {v.get('title','')[:40]}" if v.get("state") == "done"
                     else (v.get("error") or "")[:60])
            print(f"      {mark} {name}  {extra}")


def main():
    ap = argparse.ArgumentParser(description="错题截图直入错题集")
    ap.add_argument("--date", default="", help="只处理这一天（默认：今天 + 登记过的日期）")
    ap.add_argument("--all", action="store_true", help="扫全部历史日期（慎用）")
    ap.add_argument("--import", dest="imp", default="",
                    help="导入图：文件夹，或图片文件/多个文件用 | 分隔")
    ap.add_argument("--status", action="store_true", help="看状态")
    ap.add_argument("--retry", action="store_true", help="把失败的重新识别")
    ap.add_argument("--force", action="store_true", help="该日期全部重新识别（按来源图替换旧题）")
    ap.add_argument("--watch", action="store_true", help="常驻监视（每 1.5s 扫一次）")
    args = ap.parse_args()

    dates = [args.date] if args.date else None

    if args.status:
        _print_status(dates or all_dates())
        return 0

    if args.imp:
        date = args.date or _today()
        try:
            raw = args.imp.strip().strip('"').strip("'")
            p = Path(raw).expanduser()
            if p.is_dir():
                res = import_folder(raw, date)
            elif p.is_file():
                res = import_files([p], date)
            else:
                parts = [x.strip() for x in raw.split("|") if x.strip()]
                res = import_files(parts, date)
        except Exception as e:
            print(f"  ❌ {e}")
            return 1
        print(f"  📁 已导入 {len(res['copied'])} 张 → 02_错题文件/{date}/截图/")
        if res["skipped"]:
            print(f"     跳过重复 {len(res['skipped'])} 张")
        dates = [date]

    if args.watch:
        print("  👀 监视中（Ctrl+C 退出）…")
        start_worker()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n  已停止")
        return 0

    res = process_pending(dates, retry_failed=args.retry, include_all=args.all, force=args.force)
    if not res:
        pend = len(pending_images(args.date or _today(), force=args.force))
        if pend:
            print(f"  ⏳ 另一个进程正在识别（{pend} 张排队中）")
        else:
            print(f"  （{args.date or '今天'}没有待识别的图片）")
    for date, r in res.items():
        if r.get("error"):
            print(f"  ❌ {date}: {r['error']}")
        elif r.get("total"):
            print(f"  ✅ {date}: 错题集已更新 → {Path(r['doc']).name}"
                  f"（累计 {r['total']} 道，本次新增 {r['added']} 道）")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
