# -*- coding: utf-8 -*-
"""从 _reviewed_final.json 取某题的源图区域，重新 OCR 核对题干"""
import sys
import json
import base64
import io
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
from llm_provider import make_client  # noqa: E402
import pipeline  # noqa: E402
from PIL import Image  # noqa: E402

PROMPT = ("把图中红笔圈出的题目完整、逐字抄录出来，数学公式用 LaTeX"
          "（分数用 \\frac{}{}）。不要遗漏任何小题、括号、填空横线。"
          "只输出题目原文。")


def main():
    seq = int(sys.argv[1])
    qs = json.loads((BASE / "_reviewed_final.json").read_text(encoding="utf-8"))["questions"]
    q = qs[seq - 1]
    src = BASE / "02_错题文件/2026-10-24/截图" / q["_source_image"]
    regions = pipeline._red_regions(src)
    ri = int(q.get("_region") or 1) - 1
    tmp = BASE / "_t_ocr.jpg"
    pipeline.crop_region(src, regions[ri], tmp)
    im = Image.open(tmp)
    im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=92)
    b64 = base64.b64encode(buf.getvalue()).decode()
    cli = make_client(vision=True)
    for model in ("deepseek-v4.1-flash", "qwen3.8-max"):
        try:
            r = cli.chat.completions.create(
                model=model, max_tokens=4000, timeout=240,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}])
            raw = (getattr(r.choices[0].message, "content", "") or "").strip()
            if raw:
                print(f"[{seq} / {model}] OCR:")
                print(raw)
                (BASE / f"_ocr_{seq}.txt").write_text(raw, encoding="utf-8")
                tmp.unlink(missing_ok=True)
                return
            print(f"[{model}] 空回答")
        except (OSError, ValueError, RuntimeError) as e:
            print(f"[{model}] ❌ {str(e)[:80]}")
    tmp.unlink(missing_ok=True)
    print("OCR 全部失败")


if __name__ == "__main__":
    main()
