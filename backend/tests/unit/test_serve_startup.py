"""啟動順序與取不到埠時的行為(ocr-component design D16)。真的綁定由 test_second_start.py 驗。"""

import importlib.util
import json
import socket
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.config import settings
from app.listen_socket import ListenError
from app.runtime_mode import Mode

ENTRYPOINT = Path(__file__).resolve().parents[2] / "__main__.py"
AFTER_BIND = (
    "take_startup_snapshot",
    "upgrade_database_if_present",
    "load_kb_dir_override",
    "recover_knowledge_base",
    "recover_vector_store",
    "recover_components",
    "schedule_browser_open",
    "run_server",
)


def _entry() -> ModuleType:
    spec = importlib.util.spec_from_file_location("entrypoint_startup", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSocket:
    closed = False

    def close(self) -> None:
        self.closed = True


def _stub_steps(
    entry: ModuleType, monkeypatch: pytest.MonkeyPatch, fail_at: str = ""
) -> list[str]:
    calls: list[str] = []

    def stub(name: str) -> Callable[..., int]:
        def call(*args: object) -> int:
            calls.append(name)
            if name == fail_at:
                raise RuntimeError(name)
            return 0

        return call

    for name in AFTER_BIND:
        monkeypatch.setattr(entry, name, stub(name))
    return calls


@pytest.fixture(params=["", "server"], ids=["desktop", "server"])
def mode(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(settings, "MODE", request.param)
    monkeypatch.setenv("PKB_NO_BROWSER", "1")
    return str(request.param)


def _expected_steps(mode: str) -> list[str]:
    skipped = "schedule_browser_open" if mode == "server" else "take_startup_snapshot"
    return [name for name in AFTER_BIND if name != skipped]


def test_bind_comes_first(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = _entry()
    monkeypatch.setattr(entry, "check_mode_prerequisites", lambda _mode: [])
    calls = _stub_steps(entry, monkeypatch)
    sockets = [FakeSocket()]

    def bind(host: str, port: int) -> list[FakeSocket]:
        calls.append("bind")
        return sockets

    monkeypatch.setattr(entry, "open_listen_sockets", bind)
    assert entry.serve() == 0
    assert calls == ["bind", *_expected_steps(mode)]
    assert sockets[0].closed


def test_nothing_runs_when_the_port_cannot_be_taken(
    mode: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    entry = _entry()
    monkeypatch.setattr(entry, "check_mode_prerequisites", lambda _mode: [])
    calls = _stub_steps(entry, monkeypatch)

    def bind(host: str, port: int) -> list[FakeSocket]:
        raise ListenError("cannot bind 127.0.0.1 port 1 (error 10048)", in_use=True)

    def never(*args: object) -> str:
        raise AssertionError("server 模式與 PKB_NO_BROWSER 不探測、不開瀏覽器")

    monkeypatch.setattr(entry, "open_listen_sockets", bind)
    monkeypatch.setattr(entry, "identify_occupant", never)
    monkeypatch.setattr(entry.webbrowser, "open", never)
    assert entry.serve() == 3
    assert calls == []
    out = capsys.readouterr().out
    assert "error 10048" in out and "PKB_PORT" in out and out.isascii()


@pytest.mark.parametrize("failing", AFTER_BIND)
def test_any_failure_after_binding_closes_the_sockets(
    failing: str, mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if failing not in _expected_steps(mode):
        pytest.skip("這個模式不走這一步")
    entry = _entry()
    monkeypatch.setattr(entry, "check_mode_prerequisites", lambda _mode: [])
    _stub_steps(entry, monkeypatch, fail_at=failing)
    sockets = [FakeSocket(), FakeSocket()]
    monkeypatch.setattr(entry, "open_listen_sockets", lambda host, port: sockets)
    with pytest.raises(RuntimeError, match=failing):
        entry.serve()
    assert [s.closed for s in sockets] == [True, True]


class FakeServer:
    started = True
    interrupt = False
    should_exit = False
    seen: list[Any] = []

    def __init__(self, config: Any) -> None:
        FakeServer.seen = [config.app, config.host, config.port]

    def run(self, sockets: list[socket.socket]) -> None:
        FakeServer.seen.append(sockets)
        if self.interrupt:
            raise KeyboardInterrupt


@pytest.mark.parametrize(
    ("started", "interrupt", "code"),
    [(True, False, 0), (True, True, 0), (False, False, 1), (False, True, 1)],
)
def test_run_server(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    started: bool,
    interrupt: bool,
    code: int,
) -> None:
    entry = _entry()
    monkeypatch.setattr(FakeServer, "started", started)
    monkeypatch.setattr(FakeServer, "interrupt", interrupt)
    monkeypatch.setattr(entry.uvicorn, "Server", FakeServer)
    sockets: list[Any] = [object()]
    assert entry.run_server(sockets, "0.0.0.0", 8761) == code
    assert FakeServer.seen == ["app.main:app", "0.0.0.0", 8761, sockets]
    assert "http://127.0.0.1:8761" in capsys.readouterr().out


def test_run_server_sets_the_exit_probe_of_the_source_picker(monkeypatch: pytest.MonkeyPatch) -> None:
    """選擇視窗開著時結束程式:探針要看得到 `server.should_exit`,否則結束流程卡在等使用者選檔。"""
    from app.services.source_picker import service

    entry = _entry()
    servers: list[FakeServer] = []

    class Recording(FakeServer):
        def __init__(self, config: Any) -> None:
            super().__init__(config)
            servers.append(self)

    monkeypatch.setattr(entry.uvicorn, "Server", Recording)
    assert service._exit_probe() is False
    entry.run_server([], "127.0.0.1", 8761)
    assert service._exit_probe() is False
    servers[0].should_exit = True
    assert service._exit_probe() is True


# --- 取不到埠:占用者是誰 ---


class Occupant:
    """占著埠的另一方。`body` 為 None = 接受連線但永遠不回應。"""

    def __init__(self, body: bytes | None, status: int = 200, listen_after: float = 0.0) -> None:
        release = self.release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                if body is None:
                    release.wait(20)
                    return
                if status == 0:
                    self.wfile.write(b"SSH-2.0-not-http\r\n")
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler, bind_and_activate=False)
        server.daemon_threads = True
        server.server_bind()
        self.server = server
        self.port = server.server_address[1]
        self.serving = False

        def serve() -> None:
            if release.wait(listen_after):
                return
            server.server_activate()
            self.serving = True
            server.serve_forever(0.05)

        self.thread = threading.Thread(target=serve, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.release.set()
        if self.serving:
            self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


OURS = json.dumps({"mode": "desktop", "version": "1.2.3"}).encode()


@pytest.fixture
def occupant() -> Iterator[Callable[..., Occupant]]:
    made: list[Occupant] = []

    def build(*args: Any, **kwargs: Any) -> Occupant:
        made.append(Occupant(*args, **kwargs))
        return made[-1]

    yield build
    for one in made:
        one.close()


def _report(
    monkeypatch: pytest.MonkeyPatch, port: int, **kwargs: Any
) -> tuple[int, list[str], int]:
    monkeypatch.delenv("PKB_NO_BROWSER", raising=False)
    entry = _entry()
    opened: list[str] = []
    waits: list[float] = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        threading.Event().wait(0.05)

    code = entry.report_bind_failure(
        Mode.DESKTOP,
        "127.0.0.1",
        port,
        ListenError("cannot bind (error 10048)", in_use=True),
        opener=opened.append,
        sleep=wait,
        **kwargs,
    )
    return code, opened, len(waits)


def test_our_own_app_is_opened_once(
    occupant: Callable[..., Occupant], monkeypatch: pytest.MonkeyPatch
) -> None:
    port = occupant(OURS).port
    assert _report(monkeypatch, port) == (3, [f"http://127.0.0.1:{port}"], 0)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"<html>someone else</html>", 200),
        (b'{"mode": "desktop"}', 200),
        (b'["mode", "version"]', 200),
        (OURS, 404),
        (b"x", 0),
    ],
    ids=["html", "no-version", "array", "404", "not-http"],
)
def test_another_program_is_not_opened(
    occupant: Callable[..., Occupant],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    body: bytes,
    status: int,
) -> None:
    port = occupant(body, status).port
    assert _report(monkeypatch, port) == (3, [], 0)
    out = capsys.readouterr().out
    assert "another program" in out and "PKB_PORT" in out and out.isascii()


def test_a_first_copy_that_is_still_starting_is_waited_for(
    occupant: Callable[..., Occupant], monkeypatch: pytest.MonkeyPatch
) -> None:
    port = occupant(OURS, listen_after=2.5).port  # 超過一次探測的逾時(含 SYN 重送)
    code, opened, waits = _report(monkeypatch, port)
    assert (code, opened) == (3, [f"http://127.0.0.1:{port}"])
    assert waits >= 1


def test_a_silent_occupant_is_given_up_on(
    occupant: Callable[..., Occupant],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    port = occupant(None).port
    assert _report(monkeypatch, port, attempts=2) == (3, [], 1)
    assert "PKB_PORT" in capsys.readouterr().out


def test_the_default_waiting_is_bounded_like_the_browser_probe() -> None:
    defaults = _entry().report_bind_failure.__kwdefaults__
    assert (defaults["attempts"], defaults["delay"]) == (60, 0.5)


def test_an_unresolvable_host_is_not_probed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PKB_NO_BROWSER", raising=False)
    entry = _entry()

    def never(*args: object) -> str:
        raise AssertionError("不是埠被占用,沒有占用者可查")

    code = entry.report_bind_failure(
        Mode.DESKTOP, "nowhere", 1, ListenError("cannot resolve the host name"), probe=never
    )
    assert code == 3
    assert "cannot resolve the host name" in capsys.readouterr().out
