"""什麼時候可以開選擇視窗(import-source-picker D4)。預期值寫字面值。"""

import pytest

from app.services.source_picker.access import refusal

LOCAL = ("desktop", "win32", "127.0.0.1", "127.0.0.1", "127.0.0.1:8761")


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (LOCAL, None),
        (("server", "win32", "127.0.0.1", "127.0.0.1", "127.0.0.1:8761"), "server"),
        (("server", "linux", "10.0.0.2", "10.0.0.1", "nas:8761"), "server"),
        (("desktop", "linux", "127.0.0.1", "127.0.0.1", "127.0.0.1:8761"), "unsupported"),
        (("desktop", "darwin", "127.0.0.1", "127.0.0.1", "127.0.0.1:8761"), "unsupported"),
        # 來源 IP
        (("desktop", "win32", "192.168.1.9", "192.168.1.5", "192.168.1.5:8761"), "remote"),
        (("desktop", "win32", "192.168.1.5", "192.168.1.5", "192.168.1.5:8761"), None),
        (("desktop", "win32", "127.0.0.2", "127.0.0.1", "localhost:8761"), None),
        (("desktop", "win32", "::1", "::1", "[::1]:8761"), None),
        (("desktop", "win32", "::ffff:127.0.0.1", "::", "127.0.0.1:8761"), None),
        (("desktop", "win32", "::ffff:192.168.1.5", "192.168.1.5", "192.168.1.5:8761"), None),
        (("desktop", "win32", "::ffff:192.168.1.9", "192.168.1.5", "192.168.1.5:8761"), "remote"),
        (("desktop", "win32", "testclient", "testclient", "127.0.0.1"), "remote"),
        # Host
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "127.0.0.1"), None),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "localhost"), None),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "LocalHost:5173"), None),
        (("desktop", "win32", "::1", "::1", "[::1]"), None),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "evil.example"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "evil.example:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "localhost.evil.example"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "127.0.0.1.evil.example:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "mypc:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "localhost:abc"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "[evil.example]:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", "[::1]evil"), "remote"),
        # 缺任何一項
        (("desktop", "win32", None, "127.0.0.1", "127.0.0.1:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", None, "127.0.0.1:8761"), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", None), "remote"),
        (("desktop", "win32", "127.0.0.1", "127.0.0.1", ""), "remote"),
    ],
)
def test_refusal(args: tuple[str, str, str | None, str | None, str | None], expected: str | None) -> None:
    assert refusal(*args) == expected
