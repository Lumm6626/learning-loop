# -*- coding: utf-8 -*-
"""局域网诊断：列出本机网卡、扫描同网段存活设备、检查关键端口"""
import sys, socket, subprocess, ipaddress, concurrent.futures
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))


def local_ips():
    try:
        from phone_collect import get_lan_ips
        return get_lan_ips()
    except Exception:
        return []


def ping(ip: str) -> bool:
    """Windows ping，静默"""
    try:
        r = subprocess.run(
            ["ping", "-n", "1", "-w", "600", ip],
            capture_output=True, text=True, timeout=3,
        )
        return r.returncode == 0 and ("TTL=" in r.stdout or "ttl=" in r.stdout)
    except Exception:
        return False


def get_mac_table() -> dict:
    """解析 arp -a 得到 IP -> MAC"""
    table = {}
    try:
        out = subprocess.run(["arp", "-a"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=10).stdout
        import re
        for line in out.splitlines():
            m = re.match(r'\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F-]{17})', line)
            if m:
                table[m.group(1)] = m.group(2).upper()
    except Exception:
        pass
    return table


def main():
    ips = local_ips()
    if not ips:
        print("没检测到局域网 IP")
        return

    print("=" * 66)
    print("  局域网诊断")
    print("=" * 66)

    for ip in ips:
        net = ipaddress.ip_network(f"{ip}/24", strict=False)
        print(f"\n本机 IP: {ip}   网段: {net}")

        # 扫描
        hosts = [str(h) for h in net.hosts()]
        print(f"  正在扫描 {len(hosts)} 个地址（约 10~20 秒）...")
        alive = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
            for h, ok in zip(hosts, ex.map(ping, hosts)):
                if ok:
                    alive.append(h)

        macs = get_mac_table()
        print(f"\n  存活设备: {len(alive)} 台")
        print(f"  {'IP':<18} {'MAC':<20} 说明")
        print("  " + "-" * 56)
        for h in alive:
            mac = macs.get(h, "（ARP无记录）")
            note = ""
            if h == ip:
                note = "← 本机"
            elif h.endswith(".1"):
                note = "← 路由器网关"
            elif h.endswith(".255"):
                note = "← 广播"
            print(f"  {h:<18} {mac:<20} {note}")

        if len(alive) <= 2:
            print("\n  ⚠️  只看到网关，看不到其他设备")
            print("      → 极可能是路由器开了「客户端隔离 / AP隔离」")
            print("      → 手机和电脑即使连同一个 WiFi 也互相不通")
        else:
            print(f"\n  ✔ 能看到 {len(alive)-1} 台其他设备，网络没做隔离")


if __name__ == "__main__":
    main()
