"""獨占監聽埠(ocr-component design D16)。用真的 socket 與隨機埠,不碰程式的預設埠。"""

import socket
import sys
import threading
import time
from collections.abc import Iterator

import pytest

from app import listen_socket
from app.listen_socket import ListenError, open_listen_sockets

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="其他平台的 SO_REUSEADDR 允許未 listen 的重複綁定"
)


@pytest.fixture
def opened() -> Iterator[list[socket.socket]]:
    sockets: list[socket.socket] = []
    yield sockets
    for one in sockets:
        one.close()


def _rival(port: int, *, reuse: bool, host: str = "127.0.0.1") -> socket.socket:
    rival = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if reuse:
        rival.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        rival.bind((host, port))
    except OSError:
        rival.close()
        raise
    return rival


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@windows_only
def test_second_bind_fails(opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listen_socket, "RETRY_TOTAL_S", 0.0)
    port = _free_port()
    opened += open_listen_sockets("127.0.0.1", port)
    with pytest.raises(ListenError) as caught:
        opened += open_listen_sockets("127.0.0.1", port)
    assert caught.value.in_use


@windows_only
def test_a_rival_with_so_reuseaddr_is_refused(opened: list[socket.socket]) -> None:
    port = _free_port()
    opened += open_listen_sockets("127.0.0.1", port)
    with pytest.raises(OSError):
        opened.append(_rival(port, reuse=True))


@windows_only
@pytest.mark.parametrize(("first", "second"), [("127.0.0.1", "0.0.0.0"), ("0.0.0.0", "127.0.0.1")])
def test_another_copy_on_the_wildcard_address_is_refused_too(
    opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch, first: str, second: str
) -> None:
    """兩份本程式一份用預設位址、一份設了 `PKB_HOST=0.0.0.0`。

    射程:獨占 `127.0.0.1` 時,**不**帶獨占旗標的別的程式仍綁得到 `0.0.0.0`(Windows 的行為,實測);
    那不是本程式的第二份,不會動我們的資料。
    """
    monkeypatch.setattr(listen_socket, "RETRY_TOTAL_S", 0.0)
    port = _free_port()
    opened += open_listen_sockets(first, port)
    with pytest.raises(ListenError) as caught:
        opened += open_listen_sockets(second, port)
    assert caught.value.in_use


@windows_only
def test_a_port_held_with_so_reuseaddr_cannot_be_taken(
    opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listen_socket, "RETRY_TOTAL_S", 0.0)
    port = _free_port()
    opened.append(_rival(port, reuse=True))
    with pytest.raises(ListenError):
        opened += open_listen_sockets("127.0.0.1", port)


def test_ipv4_literal(opened: list[socket.socket]) -> None:
    opened += open_listen_sockets("127.0.0.1", _free_port())
    assert [s.getsockname()[0] for s in opened] == ["127.0.0.1"]


def _has_ipv6() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


@pytest.mark.skipif(not _has_ipv6(), reason="本機沒有 IPv6 loopback")
def test_ipv6_literal_and_localhost(opened: list[socket.socket]) -> None:
    opened += open_listen_sockets("::1", _free_port())
    assert [s.getsockname()[0] for s in opened] == ["::1"]
    assert opened[0].getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) != 0
    both = open_listen_sockets("localhost", _free_port())
    opened += both
    assert sorted(s.getsockname()[0] for s in both) == ["127.0.0.1", "::1"]


def test_unresolvable_host(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> object:
        raise socket.gaierror(11001, "getaddrinfo failed")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    with pytest.raises(ListenError) as caught:
        open_listen_sockets("no-such-host.invalid", 1234)
    assert not caught.value.in_use
    assert str(caught.value).isascii()


def _resolve_to(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    def resolve(host: str, port: int, *args: object, **kwargs: object) -> object:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)


def test_partial_failure_closes_what_was_bound(
    opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listen_socket, "RETRY_TOTAL_S", 0.0)
    port = _free_port()
    opened.append(_rival(port, reuse=False, host="127.0.0.2"))
    _resolve_to(monkeypatch, "127.0.0.1", "127.0.0.2")
    made: list[socket.socket] = []
    real = socket.socket

    class Recording(real):  # type: ignore[misc,valid-type]
        def __init__(self, *args: int) -> None:
            super().__init__(*args)
            made.append(self)

    monkeypatch.setattr(socket, "socket", Recording)
    with pytest.raises(ListenError):
        open_listen_sockets("two-addresses", port)
    assert len(made) == 2
    assert [s.fileno() for s in made] == [-1, -1]


def test_addresses_that_are_not_ours_are_skipped(
    opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch
) -> None:
    _resolve_to(monkeypatch, "192.0.2.1", "127.0.0.1")
    opened += open_listen_sockets("mixed", _free_port())
    assert [s.getsockname()[0] for s in opened] == ["127.0.0.1"]
    _resolve_to(monkeypatch, "192.0.2.1")
    with pytest.raises(ListenError) as caught:
        opened += open_listen_sockets("elsewhere", _free_port())
    assert not caught.value.in_use


def test_a_port_released_shortly_is_retried(opened: list[socket.socket]) -> None:
    port = _free_port()
    holder = _rival(port, reuse=False)
    holder.listen()
    threading.Timer(0.3, holder.close).start()
    started = time.monotonic()
    opened += open_listen_sockets("127.0.0.1", port)
    assert 0.25 < time.monotonic() - started < 2.0


def test_sockets_are_not_inheritable(opened: list[socket.socket]) -> None:
    opened += open_listen_sockets("127.0.0.1", _free_port())
    assert [s.get_inheritable() for s in opened] == [False]


def test_other_platforms_use_so_reuseaddr(
    opened: list[socket.socket], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listen_socket, "PLATFORM", "linux")
    opened += open_listen_sockets("127.0.0.1", _free_port())
    assert opened[0].getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
