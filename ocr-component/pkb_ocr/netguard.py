"""擋下本行程的網路連線(design D3)。元件只用隨附模型,任何連線嘗試都是缺陷。

以 audit hook 攔截,裝上後拿不掉。射程:只看得到 Python 層的 socket,原生碼自行連線看不到。
"""

import sys

_BLOCKED = frozenset(
    {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.gethostbyaddr",
        "socket.gethostbyname",
        "socket.getnameinfo",
        "socket.sendmsg",
        "socket.sendto",
    }
)

attempts: list[str] = []


class NetworkBlockedError(RuntimeError):
    pass


def _hook(event: str, args: tuple[object, ...]) -> None:
    if event in _BLOCKED:
        attempts.append(event)
        print(f"[netguard] blocked {event}", file=sys.stderr)
        raise NetworkBlockedError(f"network access is blocked: {event}")


def install() -> None:
    sys.addaudithook(_hook)
