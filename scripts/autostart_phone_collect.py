# -*- coding: utf-8 -*-
"""
🔌 手机收图 · 开机自启 安装/卸载
======================================
装完之后：电脑一开机，收图服务就在后台悄悄跑起来（无窗口），
手机随时打开就能传图，**不用再双击任何 bat、不用再点「启动收图」**。

用法:
  python scripts/autostart_phone_collect.py install     # 装开机自启
  python scripts/autostart_phone_collect.py uninstall   # 卸掉
  python scripts/autostart_phone_collect.py status      # 看状态
  python scripts/autostart_phone_collect.py start       # 现在就后台起一份
  python scripts/autostart_phone_collect.py stop        # 现在停掉
"""

import os
import sys
import json
import time
import socket
import argparse
import subprocess
import urllib.request
from pathlib import Path

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

BASE = Path(__file__).resolve().parent.parent
SCRIPT = BASE / "scripts" / "phone_collect.py"
LNK_NAME = "手机收图.lnk"
PORTS = (80, 8080, 5000)


def startup_dir() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def pythonw() -> str:
    """优先用 pythonw.exe（无控制台窗口）"""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def lnk_path() -> Path:
    return startup_dir() / LNK_NAME


def install() -> int:
    if os.name != "nt":
        print("只支持 Windows")
        return 1
    if not SCRIPT.exists():
        print(f"找不到 {SCRIPT}")
        return 1
    d = startup_dir()
    d.mkdir(parents=True, exist_ok=True)
    lnk = lnk_path()
    args = f'"{SCRIPT}" --port auto --quiet'
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';"
        "$s.Arguments='%s';"
        "$s.WorkingDirectory='%s';"
        "$s.WindowStyle=7;"
        "$s.Description='手机收图服务（后台常驻）';"
        "$s.Save()"
    ) % (str(lnk), pythonw(), args, str(BASE))
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    if not lnk.exists():
        print("创建快捷方式失败：", (r.stderr or r.stdout or "").strip()[:300])
        return 1
    print(f"✅ 已装开机自启：{lnk}")
    print(f"   目标: {pythonw()} {args}")
    print("   以后开机自动在后台跑，手机直接传图即可（无需开任何窗口）")

    # 立刻起一份，不用等下次开机
    if not probe():
        start()
    return 0


def uninstall() -> int:
    lnk = lnk_path()
    if lnk.exists():
        try:
            lnk.unlink()
            print(f"✅ 已卸载开机自启：{lnk}")
        except OSError as e:
            print(f"删除失败: {e}")
            return 1
    else:
        print("本来就没装开机自启")
    return 0


def probe() -> str:
    """探测现在是否有收图服务在跑，返回地址（没有返回空串）"""
    for p in PORTS:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/ping", timeout=1.2) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if d.get("server") == "phone_collect":
                return d.get("url") or f"http://127.0.0.1:{p}"
        except Exception:
            continue
    return ""


def start() -> int:
    url = probe()
    if url:
        print(f"收图服务已经在跑：{url}")
        return 0
    exe = pythonw()
    creationflags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    subprocess.Popen(
        [exe, str(SCRIPT), "--port", "auto", "--quiet"],
        cwd=str(BASE), creationflags=creationflags,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(40):
        time.sleep(0.25)
        url = probe()
        if url:
            print(f"✅ 已后台启动：{url}")
            return 0
    print("启动超时，检查端口 80/8080/5000 是否被别的程序占用")
    return 1


def _is_phone_collect(port: int) -> bool:
    """确认这个端口上跑的是收图服务（不盲杀 80/5000 上的其它程序）"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.2) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d.get("server") == "phone_collect"
    except Exception:
        return False


def stop() -> int:
    """按端口结束收图服务（只杀确认是本服务的 PID）"""
    url = probe()
    if not url:
        print("收图服务没在跑")
        return 0
    killed = 0
    for p in PORTS:
        if not _is_phone_collect(p):
            continue
        try:
            r = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=10)
            for line in (r.stdout or "").splitlines():
                if f":{p} " in line and "LISTENING" in line:
                    pid = line.split()[-1]
                    if pid.isdigit():
                        subprocess.run(["taskkill", "/PID", pid, "/F"],
                                       capture_output=True, timeout=10)
                        killed += 1
        except Exception:
            pass
    print(f"已停止收图服务（{killed} 个）")
    return 0


def status() -> int:
    lnk = lnk_path()
    print(f"开机自启: {'✅ 已装' if lnk.exists() else '❌ 未装'}")
    if lnk.exists():
        print(f"   快捷方式: {lnk}")
    url = probe()
    print(f"当前服务: {'✅ 运行中 ' + url if url else '❌ 未运行'}")
    if not url:
        print("   启动方式: python scripts/autostart_phone_collect.py start")
    return 0


def main():
    ap = argparse.ArgumentParser(description="手机收图 开机自启管理")
    ap.add_argument("action", choices=["install", "uninstall", "status", "start", "stop"])
    args = ap.parse_args()
    return {"install": install, "uninstall": uninstall, "status": status,
            "start": start, "stop": stop}[args.action]()


if __name__ == "__main__":
    sys.exit(main() or 0)
