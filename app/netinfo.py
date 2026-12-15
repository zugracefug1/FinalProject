"""블루투스 전용 접속 도우미 (회사 규칙: 현장 단말 접속은 블루투스만 허용).

웹앱을 0.0.0.0(모든 네트워크)에 열지 않고, **블루투스 PAN 어댑터의 IPv4 주소에만** 연다.
- 유선·무선 LAN 으로는 접속되지 않는다.
- 블루투스 어댑터가 없거나 PAN 연결 전이면 주소가 없으므로 시작하지 않는다(다른 네트워크로 대체하지 않음).
"""
import ipaddress
import json
import subprocess

BT_WORDS = ("bluetooth", "블루투스", "pan")


def adapters():
    """[(별칭, 설명, IPv4)] — Windows PowerShell Get-NetIPAddress/Get-NetAdapter 결과."""
    ps = ("$a = Get-NetAdapter | Select-Object Name, InterfaceDescription; "
          "$ip = Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress; "
          "@{a=$a; ip=$ip} | ConvertTo-Json -Depth 3 -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                             timeout=15, encoding="utf-8", errors="replace").stdout
        data = json.loads(out or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    def as_list(x):
        return x if isinstance(x, list) else ([x] if x else [])
    desc = {a.get("Name"): a.get("InterfaceDescription") or "" for a in as_list(data.get("a"))}
    return [(r.get("InterfaceAlias") or "", desc.get(r.get("InterfaceAlias"), ""), r.get("IPAddress") or "")
            for r in as_list(data.get("ip"))]


def bluetooth_ipv4():
    """블루투스 PAN 어댑터의 IPv4 목록 (링크로컬 169.254.x 는 '연결 전'으로 보고 제외)."""
    found = []
    for alias, desc, ip in adapters():
        text = f"{alias} {desc}".lower()
        if not any(w in text for w in BT_WORDS):
            continue
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.is_link_local or addr.is_loopback:
            continue
        found.append({"alias": alias, "desc": desc, "ip": ip})
    return found


if __name__ == "__main__":
    bt = bluetooth_ipv4()
    if bt:
        for b in bt:
            print(f"블루투스 주소: {b['ip']}  ({b['alias']} / {b['desc']})")
    else:
        print("블루투스 PAN 주소가 없습니다. 어댑터 장착·페어링·PAN 연결을 확인해 주십시오.")
