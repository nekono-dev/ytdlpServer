"""この PC の LAN のアドレスと、手順のページに出すネットワークの値。"""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import socket
import subprocess
import sys

from gateway import is_lan

# 指定したアドレスを持つ接続の、長さ (プレフィックス)、ゲートウェイ、DNS、自動で割り当てたか
SCRIPT = """$ErrorActionPreference = 'Stop'
$ip = Get-NetIPAddress -AddressFamily IPv4 -IPAddress '{address}'
$index = $ip.InterfaceIndex
$gateway = Get-NetRoute -InterfaceIndex $index -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1
$dns = (Get-DnsClientServerAddress -InterfaceIndex $index -AddressFamily IPv4).ServerAddresses
@{{ prefix = [int]$ip.PrefixLength; gateway = $gateway.NextHop; dns = @($dns)[0]
   dhcp = [string](Get-NetIPInterface -InterfaceIndex $index -AddressFamily IPv4).Dhcp }} | ConvertTo-Json -Compress
"""
TIMEOUT = 20


def lan_address() -> str:
    """LAN の端末から見た、この PC の IP アドレス。無ければ空文字。"""
    found = []
    # 外へ向かうときに使うアドレスを先に見る。仮想マシン用などのアドレスは、スマートフォンから開けない
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))   # UDP なので、何も送られない
        found.append(s.getsockname()[0])
    with contextlib.suppress(OSError):
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    return next((a for a in found if is_lan(a) and not a.startswith(("127.", "169.254."))), "")


def _query(address: str) -> dict:
    """Windows の設定を PowerShell で読む。"""
    if sys.platform != "win32":
        return {}
    powershell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    found = subprocess.run(  # noqa: S603 (address は ipaddress で確かめた値)
        [powershell, "-NoProfile", "-NonInteractive", "-Command", SCRIPT.format(address=address)],
        capture_output=True, timeout=TIMEOUT, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(found.stdout.decode("utf-8", "replace"))


def _ipv4(value: object) -> str | None:
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return None
    return None if ip.is_unspecified else str(ip)


def network() -> dict:
    """手順のページに出す値。取得できないものは None。"""
    values: dict = dict.fromkeys(("address", "mask", "prefix", "gateway", "dns", "dhcp"))
    address = lan_address()
    if not address:
        return values
    values["address"] = str(ipaddress.IPv4Address(address))
    try:
        found = _query(values["address"])
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print("WARNING: could not read the network settings:", e)
        return values
    prefix = found.get("prefix")
    if isinstance(prefix, int) and 0 < prefix <= 32:
        values["prefix"], values["mask"] = prefix, str(ipaddress.IPv4Network(f"0.0.0.0/{prefix}").netmask)
    values["gateway"], values["dns"] = _ipv4(found.get("gateway")), _ipv4(found.get("dns"))
    if found.get("dhcp") in ("Enabled", "Disabled"):
        values["dhcp"] = found["dhcp"] == "Enabled"
    return values
