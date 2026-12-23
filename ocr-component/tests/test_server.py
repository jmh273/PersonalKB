"""以真實子行程驗 `__main__.py`(design D2、D4)。

用主程式自己的 `Worker` 與原始位元組兩種方式對話。同時活著的元件行程最多一個
(加上 `test_engine` 留在本行程的引擎,共兩個):要另開行程的測試先 `server.close()`。
"""

import base64
import ctypes
import json
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np
import pytest

from pkb_ocr import server as server_module
from pkb_ocr.engine import Engine, Page
from pkb_ocr.selftest import EXPECTED_LINES, SELFTEST_IMAGE

ROOT = Path(__file__).resolve().parents[1]
ENTRY = str(ROOT / "__main__.py")
sys.path.append(str(ROOT.parent / "backend"))  # 只取主程式端的協定與 Worker(只用標準函式庫)

from app.services.ocr.worker import Worker  # noqa: E402

READY = {
    "protocol": 1,
    "type": "ready",
    "component_version": 1,
    "engine": "rapidocr-3.10.1/PP-OCRv6-small",
}


class Child:
    """以原始位元組和元件對話。"""

    def __init__(self, command: list[str]) -> None:
        self.process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def read(self) -> dict[str, Any]:
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        assert line.endswith(b"\n"), line
        message = json.loads(line.decode("utf-8"))
        assert isinstance(message, dict)
        return message

    def send_raw(self, line: bytes) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(line)
        self.process.stdin.flush()

    def ask(self, **message: object) -> dict[str, Any]:
        self.send_raw(json.dumps(message).encode("utf-8") + b"\n")
        return self.read()

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()


class Shared:
    def __init__(self) -> None:
        self.child: Child | None = None

    def get(self) -> Child:
        if self.child is None:
            self.child = Child([sys.executable, ENTRY, "--serve"])
            assert self.child.read() == READY
        return self.child

    def close(self) -> None:
        if self.child is not None:
            self.child.close()
            self.child = None


@pytest.fixture(scope="module")
def server() -> Iterator[Shared]:
    shared = Shared()
    yield shared
    shared.close()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def recognize(child: Child, request_id: int, image: bytes) -> dict[str, Any]:
    return child.ask(protocol=1, id=request_id, op="recognize", image=b64(image))


def texts(reply: dict[str, Any]) -> list[str]:
    return [box["text"].replace(" ", "") for box in reply["boxes"]]


def test_three_images_in_a_row(server: Shared) -> None:
    image = SELFTEST_IMAGE.read_bytes()
    for request_id in (1, 2, 3):
        reply = recognize(server.get(), request_id, image)
        assert (reply["protocol"], reply["id"], reply["type"]) == (1, request_id, "result")
        assert (reply["width"], reply["height"]) == (900, 260)
        assert texts(reply) == list(EXPECTED_LINES)
        assert isinstance(reply["elapsed_ms"], int)
        assert len(reply["boxes"][0]["points"]) == 4


@pytest.mark.parametrize(
    ("line", "request_id", "code"),
    [
        (b"garbage\n", None, "bad_request"),
        (b'{"protocol": 2, "id": 11, "op": "self_test"}\n', 11, "unsupported_protocol"),
        (b'{"protocol": 1, "id": 12, "op": "recognize", "image": "aGVsbG8="}\n', 12, "bad_image"),
    ],
)
def test_bad_requests_leave_it_serving(
    server: Shared, line: bytes, request_id: int | None, code: str
) -> None:
    child = server.get()
    child.send_raw(line)
    reply = child.read()
    assert (reply["type"], reply["id"], reply["code"]) == ("error", request_id, code)
    assert texts(recognize(child, 13, SELFTEST_IMAGE.read_bytes())) == list(EXPECTED_LINES)


def test_over_long_request_is_refused_and_skipped(server: Shared) -> None:
    child = server.get()
    child.send_raw(b"x" * (64 * 1024 * 1024 + 10) + b"\n")
    reply = child.read()
    assert (reply["id"], reply["code"]) == (None, "bad_request")
    assert child.ask(protocol=1, id=14, op="self_test") == {
        "protocol": 1,
        "id": 14,
        "type": "result",
        "ok": True,
    }


def test_closing_stdin_ends_the_process(server: Shared) -> None:
    child = server.get()
    child.close_stdin()
    assert child.process.wait(timeout=5) == 0
    server.close()


def test_the_application_worker_can_drive_it(server: Shared) -> None:
    server.close()
    worker = Worker([sys.executable, ENTRY, "--serve"], cwd=ROOT)
    try:
        ready = worker.start()
        assert (ready.protocol, ready.component_version) == (1, 1)
        page = worker.recognize(SELFTEST_IMAGE.read_bytes())
        assert [box.text.replace(" ", "") for box in page.boxes] == list(EXPECTED_LINES)
        worker.self_test()
    finally:
        worker.close()
    assert worker.returncode == 0


# 第三方套件(含原生碼)在載入時往 stdout 印字,不能混進協定。
NOISY = """
import os, sys
sys.path.insert(0, sys.argv[1])
from pkb_ocr import engine, server
original = engine.create_engine
def noisy(threads):
    print("noise from python", flush=True)
    os.write(1, b"noise from native code\\n")
    return original(threads)
engine.create_engine = noisy
raise SystemExit(server.main(["--serve"]))
"""


def test_printing_to_stdout_does_not_reach_the_protocol(server: Shared) -> None:
    server.close()
    child = Child([sys.executable, "-c", NOISY, str(ROOT)])
    try:
        assert child.read() == READY
    finally:
        child.close()


def pid_alive(pid: int) -> bool:
    # 🔴 Windows 上不可用 os.kill(pid, 0):那會直接結束該行程。
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    code = ctypes.c_ulong()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return bool(ok) and code.value == 259


# 扮演主程式:啟動元件、(可選)送一張要辨識很久的圖,然後等著被強制結束。
PARENT = """
import base64, json, subprocess, sys, time
entry, mode, image = sys.argv[1:4]
child = subprocess.Popen([sys.executable, entry, "--serve", "--threads", "1"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
assert child.stdout.readline()
if mode == "busy":
    data = base64.b64encode(open(image, "rb").read()).decode()
    child.stdin.write(json.dumps({"protocol": 1, "id": 1, "op": "recognize", "image": data}).encode() + b"\\n")
    child.stdin.flush()
print(child.pid, flush=True)
time.sleep(120)
"""


def crowded_page(path: Path) -> Path:
    sample = cv2.imdecode(np.frombuffer(SELFTEST_IMAGE.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    assert sample is not None
    ok, data = cv2.imencode(".png", np.tile(sample, (14, 3, 1)))
    assert ok
    path.write_bytes(data.tobytes())
    return path


@pytest.mark.skipif(sys.platform != "win32", reason="the component only ships for Windows")
@pytest.mark.parametrize("mode", ["idle", "busy"])
def test_killing_the_parent_ends_the_component(server: Shared, tmp_path: Path, mode: str) -> None:
    server.close()
    image = str(crowded_page(tmp_path / "page.png"))
    parent = subprocess.Popen(
        [sys.executable, "-c", PARENT, ENTRY, mode, image], stdout=subprocess.PIPE
    )
    pid = 0
    try:
        assert parent.stdout is not None
        pid = int(parent.stdout.readline())
        time.sleep(0.5)
        assert pid_alive(pid)
        parent.kill()
        parent.wait()
        deadline = time.monotonic() + 5
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not pid_alive(pid), "the component outlived its parent"
    finally:
        parent.kill()
        parent.wait()
        if pid and pid_alive(pid):  # 只結束自己啟動的
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)


def run_entry(*args: str) -> "subprocess.CompletedProcess[bytes]":
    return subprocess.run(
        [sys.executable, ENTRY, *args], cwd=ROOT, capture_output=True, timeout=60, check=False
    )


def test_self_test_flag_passes(server: Shared) -> None:
    server.close()
    done = run_entry("--self-test")
    assert done.returncode == 0, done.stderr
    assert b"self-test ok" in done.stdout


def test_self_test_reports_a_difference() -> None:
    class Wrong:
        def recognize(self, image: bytes) -> object:
            return Page(1, 1, ())

    from pkb_ocr import selftest

    problems = selftest.run(cast(Engine, Wrong()))
    assert len(problems) == 1 and EXPECTED_LINES[0] in problems[0]


def test_version_flag() -> None:
    done = run_entry("--version")
    assert done.returncode == 0
    assert done.stdout.decode("utf-8").strip() == (
        "component 1, protocol 1, engine rapidocr-3.10.1/PP-OCRv6-small"
    )


@pytest.mark.parametrize("args", [(), ("--threads", "4"), ("--serve", "--threads", "0")])
def test_usage_errors_exit_2(args: tuple[str, ...]) -> None:
    done = run_entry(*args)
    assert done.returncode == 2
    assert b"usage:" in done.stderr


@pytest.mark.parametrize(("cores", "threads"), [(16, 4), (4, 4), (2, 2), (None, 1)])
def test_default_thread_count(
    monkeypatch: pytest.MonkeyPatch, cores: int | None, threads: int
) -> None:
    monkeypatch.setattr("os.cpu_count", lambda: cores)
    assert server_module.default_threads() == threads
