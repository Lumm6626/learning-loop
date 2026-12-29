# -*- coding: utf-8 -*-
"""
📡 公网隧道模式（手机和电脑不在同一个 WiFi 也能传图）
====================================================
原理：**电脑主动向外建隧道**，手机访问一个临时公网网址。
    不要求同一 WiFi、不用改路由器、不用动防火墙。

主用 **cloudflared 快速隧道**（Cloudflare 免费、免注册、免登录）：
    第一次跑会自动下载 cloudflared.exe（~35MB）到 tools/ 目录，以后直接用。
    会得到一个 https://xxx-yyyy-zzzz.trycloudflare.com 的临时网址，
    手机用任何网络（流量 / 别的 WiFi）扫码就能用 —— 拍照、选图、错题截图自动进错题集，
    功能跟局域网一模一样。

安全：每次运行生成一个随机口令，只对「经隧道进来的请求」生效
    （局域网直连不受影响），二维码里已经把口令带上，扫码即用；
    别人拿到域名没口令也传不了。

兑底：cloudflared 下载不了 / 用不了 时，回退到 localtunnel（npx）。

用法:
  python scripts/tunnel_mode.py                # 默认：cloudflared
  python scripts/tunnel_mode.py --localtunnel  # 强制用 localtunnel
  python scripts/tunnel_mode.py --no-download  # 不自动下载 cloudflared
"""

import os
import re
import sys
import json
import time
import socket
import secrets
import argparse
import subprocess
import threading
import urllib.request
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

TOOLS_DIR = BASE / "tools"
CLOUDFLARED = TOOLS_DIR / "cloudflared.exe"
CLOUDFLARED_URL = ("https://github.com/cloudflare/cloudflared/releases/latest/download/"
                   "cloudflared-windows-amd64.exe")
PORT_CANDIDATES = [5000, 8080, 80]
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
TUNNEL_URL_FILE = BASE / "_tunnel_url.txt"
TUNNEL_QR_NAME = "qr_tunnel.png"


def ok(msg):
    print(f"  ✅ {msg}", flush=True)


def info(msg):
    print(f"  {msg}", flush=True)


def step(n, msg):
    print(f"\n  {n}. {msg}", flush=True)


# ===== 收图服务实例（带口令，专门给隧道用）=====

def port_free(port: int) -> bool:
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


def probe_port(port: int, timeout: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d.get("server") == "phone_collect"
    except Exception:
        return False


def pick_port() -> int:
    for p in PORT_CANDIDATES:
        if port_free(p):
            return p
    return 0


def start_collect(key: str, port: int):
    """起一个带口令的收图服务子进程（专供隧道用），返回进程对象"""
    cmd = [sys.executable, str(BASE / "scripts" / "phone_collect.py"),
           "--port", str(port), "--quiet", "--access-key", key, "--no-addr-file"]
    proc = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    for _ in range(60):
        time.sleep(0.25)
        if proc.poll() is not None:
            return None
        if probe_port(port, timeout=0.8):
            return proc
    try:
        proc.terminate()
    except OSError:
        pass
    return None


# ===== cloudflared =====

def ensure_cloudflared(no_download: bool = False):
    """确保 tools/cloudflared.exe 可用，返回路径或 None"""
    if CLOUDFLARED.exists() and CLOUDFLARED.stat().st_size > 5 * 1024 * 1024:
        return CLOUDFLARED
    if no_download:
        return None
    if os.name != "nt":
        return None
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    part = CLOUDFLARED.with_suffix(".exe.part")
    info("首次运行：下载 cloudflared（约 35MB，只需一次）…")
    try:
        req = urllib.request.Request(CLOUDFLARED_URL, headers={"User-Agent": "Mozilla/5.0"})
        got = 0
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            last = time.time()
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if time.time() - last > 1.0:
                    last = time.time()
                    pct = f"{got / total * 100:.0f}%" if total else f"{got // 1048576}MB"
                    print(f"\r     {pct} ({got // 1024} KB)", end="", flush=True)
        print()
        if got < 5 * 1024 * 1024:
            raise RuntimeError(f"下载不完整（{got} 字节）")
        os.replace(part, CLOUDFLARED)
        ok(f"cloudflared 已下载: {CLOUDFLARED}")
        return CLOUDFLARED
    except Exception as e:
        print()
        info(f"⚠️ cloudflared 下载失败: {type(e).__name__}: {str(e)[:80]}")
        try:
            part.unlink()
        except OSError:
            pass
        return None


def start_cloudflared(port: int):
    """起 cloudflared 快速隧道，返回 (进程, 公网 https 域名)"""
    cmd = [str(CLOUDFLARED), "tunnel", "--no-autoupdate",
           "--url", f"http://127.0.0.1:{port}"]
    proc = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", bufsize=1,
                            creationflags=CREATE_NO_WINDOW)
    lines = []
    found = {"url": None}

    def _reader():
        try:
            for raw in proc.stdout:
                lines.append(raw.rstrip())
                m = re.search(r"https://[a-z0-9][a-z0-9-]*\.trycloudflare\.com", raw)
                if m and not found["url"]:
                    found["url"] = m.group(0)
        except Exception:
            pass

    threading.Thread(target=_reader, daemon=True).start()
    deadline = time.time() + 60
    while time.time() < deadline and not found["url"]:
        if proc.poll() is not None:
            break
        time.sleep(0.3)
    if not found["url"]:
        try:
            proc.terminate()
        except OSError:
            pass
        info("⚠️ cloudflared 隧道没建起来：" + " | ".join(lines[-3:]))
        return None, ""
    return proc, found["url"]


# ===== localtunnel 兑底 =====

def start_localtunnel(port: int):
    cmd = f'npx -y localtunnel --port {port}'
    proc = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", shell=True, bufsize=1)
    lines = []
    found = {"url": None}

    def _reader():
        try:
            for raw in proc.stdout:
                lines.append(raw.rstrip())
                m = re.search(r"https://[a-z0-9-]+\.loca\.lt", raw)
                if m and not found["url"]:
                    found["url"] = m.group(0)
        except Exception:
            pass

    threading.Thread(target=_reader, daemon=True).start()
    deadline = time.time() + 90
    while time.time() < deadline and not found["url"]:
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    if not found["url"]:
        try:
            proc.terminate()
        except OSError:
            pass
        info("⚠️ localtunnel 也没建起来：" + " | ".join(lines[-3:]))
        return None, ""
    return proc, found["url"]


def localtunnel_password() -> str:
    try:
        with urllib.request.urlopen("https://loca.lt/mytunnelpassword", timeout=12) as r:
            return r.read().decode("utf-8", "replace").strip()
    except Exception:
        return "（自动获取失败：手动访问 https://loca.lt/mytunnelpassword 查看）"


# ===== 展示 / 收尾 =====

def write_tunnel_url(url: str, how: str, port: int = 0) -> None:
    """第1行 = 公网网址（带口令）；第2行 = 本地端口（看板用它判断隧道还活不活）"""
    try:
        TUNNEL_URL_FILE.write_text(
            f"{url}\n{port}\n{how} {time.strftime('%Y-%m-%d %H:%M:%S')}\n",
            encoding="utf-8")
    except OSError:
        pass


def clear_tunnel_url() -> None:
    try:
        TUNNEL_URL_FILE.unlink()
    except OSError:
        pass


def print_qr(url: str):
    """看板上用的二维码图片 + 终端里也画一份"""
    try:
        import phone_collect as PC
        p = PC.make_qr_png(url, TUNNEL_QR_NAME,
                           text=re.sub(r"^https?://", "", url).replace("/?k=", "  🔑 "))
        if p:
            info(f"二维码图片: {p}（看板顶部也能看到）")
    except Exception as e:
        info(f"（二维码图片生成失败: {e}）")
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="公网隧道：手机不在同一 WiFi 也能传图")
    ap.add_argument("--localtunnel", action="store_true", help="强制用 localtunnel（旧方案）")
    ap.add_argument("--no-download", action="store_true", help="不自动下载 cloudflared")
    args = ap.parse_args()

    print()
    print("=" * 62)
    print("  📡 公网隧道模式（手机和电脑不在同一 WiFi 也能传图）")
    print("=" * 62)

    # ---- 1. 起一个带口令的收图服务 ----
    step(1, "启动收图服务（带随机口令）…")
    key = secrets.token_urlsafe(4).replace("-", "a").replace("_", "b")[:6]
    port = pick_port()
    if not port:
        info("❌ 端口 5000/8080/80 都被占用，先关掉多余的收图服务再跑")
        input("  按回车退出")
        return 1
    collect_proc = start_collect(key, port)
    if not collect_proc:
        info(f"❌ 收图服务没起起来（端口 {port}）")
        input("  按回车退出")
        return 1
    ok(f"收图服务就绪：127.0.0.1:{port}  口令：{key}")

    # ---- 2. 建隧道 ----
    tunnel_proc, public = None, ""
    how = ""
    if not args.localtunnel:
        step(2, "建立公网隧道（cloudflared）…")
        exe = ensure_cloudflared(no_download=args.no_download)
        if exe:
            tunnel_proc, public = start_cloudflared(port)
            how = "cloudflared"
        if not public:
            info("改用 localtunnel 兑底…")
    if not public:
        step(2, "建立公网隧道（localtunnel / npx）…")
        info("（首次会下载组件，约需 10~30 秒）")
        tunnel_proc, public = start_localtunnel(port)
        how = "localtunnel"

    if not public:
        info("❌ 隧道没建起来（网络可能被拦，或 npx / cloudflared 用不了）")
        info("   备选方案：手机开热点 → 电脑连热点（同一 WiFi 即可）")
        try:
            collect_proc.terminate()
        except OSError:
            pass
        input("  按回车退出")
        return 1

    url = f"{public}/?k={key}"
    ok(f"隧道就绪：{public}")

    # ---- 3. 展示 ----
    print()
    print("=" * 62)
    print("  ✅ 手机用【任何网络】（流量 / 别的 WiFi）都能传了")
    print("=" * 62)
    print(f"  手机上打开:  {url}")
    print("  （扫码最省事，口令已经带在二维码里）")
    if how == "localtunnel":
        print(f"\n  首次会看到一个英文提示页，输入密码:  {localtunnel_password()}")
    print()
    print("  说明:")
    print("    · 这个网址是临时的，每次重启都会变 → 每次扫码即可")
    print("    · 看板（状态看板.bat）顶部会自动显示这个公网地址和二维码")
    print("    · 语音/图片同样走「✂️ 错题截图」模式 → 自动进错题集")
    print("    · 用局域网时照旧用原来的局域网地址（不受口令影响）")
    print("    · 用完关掉这个窗口即可，隧道同时关闭")
    print()
    print("  按 Ctrl+C 停止")
    print("=" * 62)
    print()
    write_tunnel_url(url, how, port)
    print_qr(url)
    print()

    # ---- 4. 等结束 ----
    try:
        while tunnel_proc is not None and tunnel_proc.poll() is None:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        clear_tunnel_url()
        for p in (tunnel_proc, collect_proc):
            try:
                if p is not None and p.poll() is None:
                    p.terminate()
            except OSError:
                pass
        print("\n  隧道已关闭。")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
