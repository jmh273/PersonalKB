"""啟動時獨占監聽埠(ocr-component design D16):取得埠之後才可以動資料,綁定本身就是「只有一份在動資料」的鎖。

位址照 `getaddrinfo` 的結果逐一綁定,行為與 `asyncio` 的 `create_server(host, port)` 一致。
🔴 MUST NOT 改用 `uvicorn.Config.bind_socket()`:它寫死 `SO_REUSEADDR`,Windows 上第二份也綁得起來。
socket 維持不可繼承(Python 的預設),否則子行程會在主程式結束後繼續占住埠。
"""

import errno
import socket
import sys
import time
from typing import Any

PLATFORM = sys.platform  # 測試替換點
RETRY_DELAY_S = 0.2
RETRY_TOTAL_S = 1.0  # 強制結束舊行程後,埠可能短暫仍被占用

_WSAEACCES, _WSAEADDRINUSE, _WSAEADDRNOTAVAIL = 10013, 10048, 10049
_IN_USE = frozenset({errno.EADDRINUSE, _WSAEADDRINUSE, _WSAEACCES})
_NOT_OURS = frozenset({errno.EADDRNOTAVAIL, _WSAEADDRNOTAVAIL})


class ListenError(OSError):
    """取不到監聽埠;訊息是英文 ASCII。`in_use`:埠被占用(另一份本程式或別的程式)。"""

    def __init__(self, message: str, *, in_use: bool = False) -> None:
        super().__init__(message)
        self.in_use = in_use


def _codes(exc: OSError) -> set[int]:
    return {code for code in (exc.errno, getattr(exc, "winerror", None)) if code is not None}


def _configure(sock: socket.socket, family: int) -> None:
    # Windows 的 SO_REUSEADDR 允許第二份綁同一個埠;其他平台的它只放行 TIME_WAIT。
    option = getattr(socket, "SO_EXCLUSIVEADDRUSE", None) if PLATFORM == "win32" else None
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR if option is None else option, 1)
    if family == socket.AF_INET6:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)


def _bind_one(info: tuple[Any, ...]) -> socket.socket | None:
    """本機沒有這個位址或不支援這個協定族 → None。"""
    family, kind, proto, _, address = info
    try:
        sock = socket.socket(family, kind, proto)
    except OSError:
        return None
    try:
        _configure(sock, family)
        sock.bind(address)
    except OSError as exc:
        sock.close()
        codes = _codes(exc)
        if codes & _NOT_OURS:
            return None
        raise ListenError(
            f"cannot bind {address[0]} port {address[1]} (error {max(codes, default=0)})",
            in_use=bool(codes & _IN_USE),
        ) from exc
    return sock


def _bind_all(infos: list[tuple[Any, ...]]) -> list[socket.socket]:
    bound: list[socket.socket] = []
    try:
        for info in dict.fromkeys(infos):
            sock = _bind_one(info)
            if sock is not None:
                bound.append(sock)
        if not bound:
            raise ListenError("no address on this computer matches the host name")
    except BaseException:
        for sock in bound:
            sock.close()
        raise
    return bound


def open_listen_sockets(host: str, port: int) -> list[socket.socket]:
    """綁定(不 listen)`host:port` 的每個位址;任何一個被占用就整個失敗。"""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)
    except (OSError, UnicodeError) as exc:
        raise ListenError("cannot resolve the host name") from exc
    deadline = time.monotonic() + RETRY_TOTAL_S
    while True:
        try:
            return _bind_all(list(infos))
        except ListenError as exc:
            if not exc.in_use or time.monotonic() >= deadline:
                raise
        time.sleep(RETRY_DELAY_S)
