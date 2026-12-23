"""先獨占監聽埠再動資料(ocr-component design D16):以真實子行程執行 `__main__.py`。

一律用隨機埠、丟棄式資料目錄、`PKB_NO_BROWSER=1`;只結束自己啟動的行程。
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
ENTRYPOINT = BACKEND / "__main__.py"


class App:
    def __init__(self, data: Path, logs: Path) -> None:
        self.data = data
        self.logs = logs
        self.started: list[subprocess.Popen[bytes]] = []
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = int(probe.getsockname()[1])

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PKB_")}
        env.update(PKB_DATA_DIR=str(self.data), PKB_PORT=str(self.port), PKB_NO_BROWSER="1")
        return env

    def log(self) -> Path:
        return self.logs / f"run{len(self.started)}.log"

    def start(self) -> subprocess.Popen[bytes]:
        with open(self.logs / f"run{len(self.started) + 1}.log", "wb") as out:
            process = subprocess.Popen(
                [sys.executable, str(ENTRYPOINT)],
                cwd=BACKEND,
                env=self.env(),
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        self.started.append(process)
        return process

    def responds(self) -> bool:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(f"http://127.0.0.1:{self.port}/api/v1/mode", timeout=1) as reply:
                return bool(reply.status == 200)
        except OSError:
            return False

    def wait_ready(self, process: subprocess.Popen[bytes]) -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            assert process.poll() is None, self.log().read_text(errors="replace")
            if self.responds():
                return
            time.sleep(0.1)
        pytest.fail("the server did not become ready")

    def stop_all(self) -> None:
        for process in self.started:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)


@pytest.fixture
def app(tmp_path: Path) -> Iterator[App]:
    data, logs = tmp_path / "data", tmp_path / "logs"
    data.mkdir()
    logs.mkdir()
    built = App(data, logs)
    yield built
    built.stop_all()


def _leftovers(data: Path) -> None:
    """上次中斷留下的東西,加一個空的資料庫檔(升級會寫它)。"""
    for name in ("ocr-work", "ocr-old"):
        (data / name).mkdir()
        (data / name / "marker").write_text(name, encoding="utf-8")
    (data / "personalkb.db").write_bytes(b"")


def _tree(root: Path) -> dict[str, bytes | None]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
        for p in root.rglob("*")
    }


def test_a_start_that_cannot_get_the_port_touches_nothing(app: App) -> None:
    _leftovers(app.data)
    before = _tree(app.data)
    with socket.socket() as holder:  # 占住但不 listen:第一份正在啟動的樣子
        if sys.platform == "win32":
            holder.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        holder.bind(("127.0.0.1", app.port))
        second = app.start()
        assert second.wait(timeout=60) == 3, app.log().read_text(errors="replace")
    assert _tree(app.data) == before
    assert f"port {app.port}" in app.log().read_text(encoding="ascii")


def test_control_the_same_folder_is_cleaned_when_the_port_is_free(app: App) -> None:
    """對照組:證明上一條的資料目錄有鑑別力。"""
    _leftovers(app.data)
    app.wait_ready(app.start())
    assert not (app.data / "ocr-work").exists()
    assert not (app.data / "ocr-old").exists()
    assert (app.data / "ocr" / "marker").is_file()
    assert (app.data / "personalkb.db").stat().st_size > 0


def test_a_second_start_leaves_the_first_alone_and_restart_works(app: App) -> None:
    first = app.start()
    app.wait_ready(first)
    (app.data / "ocr-work").mkdir(exist_ok=True)
    (app.data / "ocr-work" / "marker").write_text("installing", encoding="utf-8")
    second = app.start()
    assert second.wait(timeout=60) == 3, app.log().read_text(errors="replace")
    assert (app.data / "ocr-work" / "marker").is_file()
    assert first.poll() is None and app.responds()
    first.kill()
    first.wait(timeout=30)
    app.wait_ready(app.start())  # 立刻重開:不誤判埠被占用
