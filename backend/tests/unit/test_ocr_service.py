"""對內介面(design D5、D6、D10):可用性、辨識、維護期間、閒置關閉。"""

import asyncio
import json
import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.services.components import pins, status
from app.services.ocr import service, worker
from app.version import DATA_DIR_ENV
from tests.fakes.components import install_fake
from tests.fakes.processes import logged_pids, wait_gone

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_component.py"


class Component:
    def __init__(self, root: Path) -> None:
        self.folder = root / "ocr"
        self.log = str(root / "pids.log")
        self.behavior = "ok"
        self.extra: list[str] = []

    def command(self, folder: Path) -> list[str]:
        return [sys.executable, str(FAKE), self.behavior, "--log", self.log, *self.extra]

    def install(self, behavior: str = "ok", *extra: str) -> None:
        install_fake(self.folder)
        self.behavior, self.extra = behavior, list(extra)

    def starts(self) -> list[int]:
        return logged_pids(self.log)


@pytest.fixture
def component(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Component]:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(status, "PLATFORM", "win32")
    monkeypatch.setattr(pins, "OCR_PIN", None)
    monkeypatch.setattr(worker, "PAGE_TIMEOUT_S", 10.0)
    fake = Component(tmp_path)
    monkeypatch.setattr(service, "command_for", fake.command)
    yield fake
    service.reset()
    assert wait_gone(fake.starts()) == [], "殘留子行程"


async def _until_busy() -> None:
    while not service.is_busy():
        await asyncio.sleep(0.01)


async def test_without_a_component_nothing_is_started_or_connected(
    component: Component, monkeypatch: pytest.MonkeyPatch
) -> None:
    touched: list[object] = []

    def record(*args: object, **kwargs: object) -> None:
        touched.append(args)
        raise AssertionError("不該發生")

    monkeypatch.setattr(subprocess, "Popen", record)
    monkeypatch.setattr(socket.socket, "connect", record)
    monkeypatch.setattr(socket, "getaddrinfo", record)
    assert service.availability() == service.Availability(False, "not_installed", "尚未提供下載", "install")
    with pytest.raises(service.OcrUnavailableError) as caught:
        await service.recognize(b"img")
    assert caught.value.code == "not_installed"
    assert touched == []


@pytest.mark.parametrize("code", ["unsupported", "broken", "incompatible"])
async def test_unavailable_codes(component: Component, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    component.install()
    if code == "unsupported":
        monkeypatch.setattr(status, "PLATFORM", "linux")
    elif code == "broken":
        (component.folder / "component.json").write_text("garbage", encoding="utf-8")
    else:
        monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    with pytest.raises(service.OcrUnavailableError) as caught:
        await service.recognize(b"img")
    assert caught.value.code == code
    assert component.starts() == []


async def test_three_images_share_one_child(component: Component) -> None:
    component.install()
    assert service.availability() == service.Availability(True)
    pages = [await service.recognize(bytes([i])) for i in range(3)]
    assert len(component.starts()) == 1
    assert len({json.loads(page.engine)["pid"] for page in pages}) == 1
    assert Path(json.loads(pages[0].engine)["cwd"]) == component.folder


async def test_concurrent_calls_are_serialised_on_one_child(component: Component) -> None:
    component.install("ok", "--delay", "0.1")
    pages = await asyncio.gather(*(service.recognize(bytes([i])) for i in range(3)))
    assert [page.boxes[0].text for page in pages] == ["中文 AA==", "中文 AQ==", "中文 Ag=="]
    assert len(component.starts()) == 1


async def test_crash_is_reported_and_the_next_call_restarts(component: Component, tmp_path: Path) -> None:
    component.install("crash_once", "--marker", str(tmp_path / "crashed"))
    with pytest.raises(service.OcrFailedError) as caught:
        await service.recognize(b"a")
    assert caught.value.code == "crashed"
    assert (await service.recognize(b"a")).width == 100
    assert len(component.starts()) == 2


async def test_maintenance_waits_for_the_current_image_and_blocks_new_ones(component: Component) -> None:
    component.install("ok", "--delay", "0.5")
    current = asyncio.create_task(service.recognize(b"a"))
    await _until_busy()
    queued = asyncio.create_task(service.recognize(b"b"))
    await asyncio.sleep(0.05)
    async with service.maintenance():
        assert current.done() and current.result().width == 100
        assert wait_gone(component.starts(), 0) == []  # 子行程已經關掉,資料夾沒人占用
        assert service.availability() == service.Availability(False, "maintenance", "元件暫時不可用")
        with pytest.raises(service.OcrUnavailableError) as caught:
            await service.recognize(b"c")
        assert caught.value.code == "maintenance"
    with pytest.raises(service.OcrUnavailableError):
        await queued
    assert (await service.recognize(b"d")).width == 100


async def test_cancelled_maintenance_does_not_stay_locked(component: Component) -> None:
    component.install("ok", "--delay", "0.3")
    current = asyncio.create_task(service.recognize(b"a"))
    await _until_busy()

    async def enter() -> None:
        async with service.maintenance():
            pass

    waiting = asyncio.create_task(enter())
    await asyncio.sleep(0.05)
    waiting.cancel()
    await current
    assert service.availability().available
    assert (await asyncio.wait_for(service.recognize(b"b"), 5)).width == 100


async def test_idle_child_is_closed(component: Component, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "IDLE_SECONDS", 0.2)
    component.install()
    await service.recognize(b"a")
    assert await asyncio.to_thread(wait_gone, component.starts()) == []
    await service.recognize(b"b")
    assert len(component.starts()) == 2


async def test_idle_timer_does_not_cut_off_a_running_image(
    component: Component, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "IDLE_SECONDS", 0.1)
    component.install("ok", "--delay", "0.4")
    await service.recognize(b"a")
    assert (await service.recognize(b"b")).width == 100


def test_real_command_is_the_executable_in_the_folder(tmp_path: Path) -> None:
    assert service.command_for(tmp_path)[:2] == [str(tmp_path / "pkb-ocr.exe"), "--serve"]


# --- pdf-ocr D13:執行緒數與結束 ---


@pytest.mark.parametrize(("cores", "threads"), [(2, "2"), (16, "4"), (None, "1")])
def test_the_command_passes_a_thread_count_from_the_core_count(
    monkeypatch: pytest.MonkeyPatch, cores: int | None, threads: str
) -> None:
    monkeypatch.setattr(os, "cpu_count", lambda: cores)
    command = service.command_for(Path("x"))
    assert command[1:] == ["--serve", "--threads", threads]


async def test_shutdown_ends_the_child_and_releases_every_waiting_call(component: Component) -> None:
    component.install("hang")
    first = asyncio.create_task(service.recognize(b"one"))
    await _until_busy()
    while not component.starts():
        await asyncio.sleep(0.01)
    second = asyncio.create_task(service.recognize(b"two"))
    await asyncio.sleep(0.05)
    service.shutdown()
    for task in (first, second):
        with pytest.raises(service.OcrFailedError) as caught:
            await asyncio.wait_for(task, 5)
        assert caught.value.code == "crashed"
    assert len(component.starts()) == 1, "結束後不可再起新的子行程"
    assert wait_gone(component.starts()) == []
