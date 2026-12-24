"""什麼時候可以開選擇視窗(design D4)。純函式,只收字串。"""

import ipaddress
from typing import Literal

Refusal = Literal["server", "remote", "unsupported"]
Address = ipaddress.IPv4Address | ipaddress.IPv6Address


def _address(text: str) -> Address | None:
    """IP 字面值;IPv4 對映的 IPv6 還原成 IPv4。不是 IP → None。"""
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _host_is_local_name(header: str) -> bool:
    """`Host` 的主機名是 `localhost` 或 IP 字面值(可帶埠)。網域名稱一律不算:DNS 重新綁定靠的就是網域名稱。"""
    if header.startswith("["):
        name, closed, rest = header[1:].partition("]")
        if not closed or (rest and not (rest.startswith(":") and rest[1:].isdigit())):
            return False
        return ":" in name and _address(name) is not None
    name, colon, port = header.partition(":")
    if colon and not port.isdigit():
        return False
    return name.lower() == "localhost" or _address(name) is not None


def refusal(
    mode: str, platform: str, client: str | None, server: str | None, host_header: str | None
) -> Refusal | None:
    """不能開的原因;可以開 → None。缺任何一項連線資訊都當成不可用。

    `client` 是連線的來源 IP、`server` 是這條連線的本地位址、`host_header` 是 `Host` 標頭。
    """
    if mode != "desktop":
        return "server"
    if platform != "win32":
        return "unsupported"
    if not client or not server or not host_header:
        return "remote"
    source = _address(client)
    if source is None or not (source.is_loopback or source == _address(server)):
        return "remote"
    if not _host_is_local_name(host_header):
        return "remote"
    return None
