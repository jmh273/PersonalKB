"""下載、驗證、安裝、取消、移除(design D9、D10):對本機假下載伺服器與假元件。"""

import asyncio
import hashlib
import socket
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.services.components import component_files, installer, pins, status
from app.services.ocr import service, worker
from app.version import DATA_DIR_ENV
from tests.fakes.components import build_zip, install_fake
from tests.fakes.download_server import DownloadServer
from tests.fakes.processes import logged_pids, wait_gone

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_component.py"
MISMATCH = "下載的檔案與預期不符,已刪除,請再試一次"
UNREACHABLE = "連不上下載位置,請檢查網路後再試"


class Harness:
    def __init__(self, root: Path, server: DownloadServer, monkeypatch: pytest.MonkeyPatch) -> None:
        self.root = root
        self.server = server
        self.monkeypatch = monkeypatch
        self.log = str(root / "pids.log")

    def command(self, folder: Path) -> list[str]:
        behavior = (folder / "behavior.txt").read_text(encoding="utf-8")
        return [sys.executable, str(FAKE), behavior, "--log", self.log]

    def publish(self, version: int = 1, **kwargs: object) -> pins.ComponentPin:
        """做一份元件 zip 放上伺服器,並讓釘選值指向它。"""
        archive = build_zip(self.root / "served.zip", version=version, **kwargs)  # type: ignore[arg-type]
        data = archive.read_bytes()
        archive.unlink()
        self.server.payload = data
        pin = pins.ComponentPin(version, hashlib.sha256(data).hexdigest(), len(data))
        self.monkeypatch.setattr(pins, "OCR_PIN", pin)
        return pin

    async def install(self) -> str | None:
        installer.start_download()
        await asyncio.wait_for(installer.wait_idle(), 30)
        return installer.last_error()

    def installed_version(self) -> int | None:
        return status.detect().installed_version

    def files(self) -> list[str]:
        ignored = {"pids.log"}
        return sorted(
            p.relative_to(self.root).as_posix()
            for p in self.root.rglob("*")
            if p.is_file() and p.name not in ignored
        )


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Harness]:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(status, "PLATFORM", "win32")
    monkeypatch.setattr(pins, "OCR_PIN", None)  # 不依賴正式值是否已填
    monkeypatch.setattr(worker, "READY_TIMEOUT_S", 10.0)
    server = DownloadServer()
    monkeypatch.setattr(pins, "DOWNLOAD_BASE", server.base)
    built = Harness(tmp_path, server, monkeypatch)
    monkeypatch.setattr(service, "command_for", built.command)
    installer.reset()
    yield built
    installer.reset()
    service.reset()
    server.close()
    assert wait_gone(logged_pids(built.log)) == [], "殘留子行程"


@pytest.mark.parametrize("mode", ["ok", "redirect"])
async def test_download_installs(harness: Harness, mode: str) -> None:
    harness.publish()
    harness.server.mode = mode
    assert await harness.install() is None
    assert status.detect().state == "installed"
    assert harness.files() == ["ocr/behavior.txt", "ocr/component.json", "ocr/pkb-ocr.exe"]
    assert harness.server.requests[0] == "/dl/ocr-v1/pkb-ocr-v1-windows-x64.zip"
    assert installer.job() is None


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("not_found", "下載位置沒有回應正確的檔案,請稍後再試"),
        ("disconnect", UNREACHABLE),
        ("stall", "下載停住太久,請再試一次"),
        ("oversize", MISMATCH),
        ("wrong_content", MISMATCH),
    ],
)
async def test_bad_responses_leave_nothing(harness: Harness, mode: str, message: str) -> None:
    harness.monkeypatch.setattr(installer, "READ_TIMEOUT_S", 0.5)
    install_fake(harness.root / "ocr", version=1)
    harness.monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)  # 舊版在,才按得到「更新」
    harness.publish(version=2)
    harness.server.mode = mode
    assert await harness.install() == message
    assert harness.installed_version() == 1
    assert harness.files() == ["ocr/component.json", "ocr/pkb-ocr.exe"]
    assert logged_pids(harness.log) == []  # 沒有任何內容被執行


async def test_oversize_stops_as_soon_as_the_pinned_size_is_passed(harness: Harness) -> None:
    pin = harness.publish()
    harness.server.mode = "oversize"
    seen: list[int] = []
    real = component_files.open_download

    class Counting:
        def __enter__(self) -> "Counting":
            self.handle = real()
            return self

        def __exit__(self, *args: object) -> None:
            self.handle.close()

        def write(self, chunk: bytes) -> None:
            seen.append(len(chunk))
            self.handle.write(chunk)

    harness.monkeypatch.setattr(component_files, "open_download", Counting)
    assert await harness.install() == MISMATCH
    assert sum(seen) <= pin.zip_bytes


async def test_unreachable(harness: Harness) -> None:
    harness.publish()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    harness.monkeypatch.setattr(pins, "DOWNLOAD_BASE", f"http://127.0.0.1:{port}/dl")
    assert await harness.install() == UNREACHABLE
    assert harness.files() == []


async def test_not_enough_space_does_not_connect(harness: Harness) -> None:
    pin = harness.publish()
    needed = pin.zip_bytes + 600 * 1048576
    harness.monkeypatch.setattr(component_files, "free_bytes", lambda: needed - 1)
    assert await harness.install() == "磁碟空間不足,需要約 601 MB"
    assert harness.server.requests == []
    assert harness.files() == []


async def test_failed_self_test_keeps_the_old_version(harness: Harness) -> None:
    install_fake(harness.root / "ocr", version=1)
    harness.monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    harness.publish(version=2, behavior="fail_self_test")
    assert await harness.install() == "元件無法在這台電腦執行"
    assert harness.installed_version() == 1
    assert harness.files() == ["ocr/component.json", "ocr/pkb-ocr.exe"]
    assert len(logged_pids(harness.log)) == 1


async def test_component_that_cannot_start_is_not_installed(harness: Harness) -> None:
    harness.publish(behavior="exit_at_start")
    assert await harness.install() == "元件無法在這台電腦執行"
    assert harness.files() == []


async def test_update_changes_the_version(harness: Harness) -> None:
    install_fake(harness.root / "ocr", version=1)
    harness.monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    harness.publish(version=2)
    assert await harness.install() is None
    assert harness.installed_version() == 2
    assert not (harness.root / "ocr-old").exists()


@pytest.mark.parametrize("kwargs", [{"protocol": 2}, {"extra": {"evil.txt": b"x"}}])
async def test_bad_package_is_not_installed(harness: Harness, kwargs: dict[str, object]) -> None:
    harness.publish(**kwargs)  # type: ignore[arg-type]
    assert await harness.install() == "安裝失敗,請再試一次"
    assert harness.files() == []
    assert logged_pids(harness.log) == []


async def test_descriptor_version_must_match_the_pin(harness: Harness) -> None:
    pin = harness.publish(version=1)
    harness.monkeypatch.setattr(pins, "OCR_PIN", pins.ComponentPin(3, pin.sha256, pin.zip_bytes))
    assert await harness.install() == "安裝失敗,請再試一次"
    assert harness.files() == []


async def test_progress_rises_to_the_total(harness: Harness) -> None:
    pin = harness.publish(extra={"ocr/padding": b"p" * 200_000})
    harness.server.mode = "slow"
    installer.start_download()
    assert installer.job() == installer.JobProgress("downloading", 0, pin.zip_bytes)
    seen: list[int] = []
    while (current := installer.job()) is not None:
        if current.phase == "downloading":
            seen.append(current.done_bytes)
        await asyncio.sleep(0.02)
    assert seen == sorted(seen)
    assert len(set(seen)) >= 5
    assert max(seen) <= pin.zip_bytes
    assert installer.last_error() is None


async def test_second_request_is_refused_and_the_first_finishes(harness: Harness) -> None:
    harness.publish()
    installer.start_download()
    with pytest.raises(installer.InstallRefusedError, match="正在下載"):
        installer.start_download()
    await installer.wait_idle()
    assert status.detect().state == "installed"
    assert len(harness.server.requests) == 1


async def test_refusals(harness: Harness) -> None:
    with pytest.raises(installer.InstallRefusedError, match="尚未提供下載"):
        installer.start_download()
    harness.publish()
    harness.monkeypatch.setattr(status, "PLATFORM", "linux")
    with pytest.raises(installer.InstallRefusedError, match="只支援 Windows 版"):
        installer.start_download()
    harness.monkeypatch.setattr(status, "PLATFORM", "win32")
    install_fake(harness.root / "ocr")
    with pytest.raises(installer.InstallRefusedError, match="已安裝"):
        installer.start_download()
    assert harness.server.requests == []


async def _wait_for(condition: object) -> None:
    async with asyncio.timeout(20):
        while not condition():  # type: ignore[operator]
            await asyncio.sleep(0.02)


async def test_cancel_while_downloading(harness: Harness) -> None:
    harness.publish()
    harness.server.mode = "stall"
    installer.start_download()
    await _wait_for(lambda: (j := installer.job()) is not None and j.done_bytes > 0)
    await installer.cancel()
    assert installer.job() is None
    assert installer.last_error() is None
    assert harness.files() == []
    await installer.cancel()  # 沒有工作時不變


async def test_cancel_during_the_self_test(harness: Harness) -> None:
    harness.monkeypatch.setattr(worker, "READY_TIMEOUT_S", 25.0)
    harness.publish(behavior="never_ready")
    installer.start_download()
    await _wait_for(lambda: len(logged_pids(harness.log)) == 1)
    assert installer.job() is not None and installer.job().phase == "installing"  # type: ignore[union-attr]
    await asyncio.wait_for(installer.cancel(), 10)
    assert installer.job() is None
    assert installer.last_error() is None
    assert harness.files() == []


async def test_cancel_is_refused_once_the_swap_started(harness: Harness) -> None:
    harness.publish()
    entered, release = threading.Event(), threading.Event()
    real = component_files.swap_in

    def slow_swap(new: Path) -> None:
        entered.set()
        release.wait(20)
        real(new)

    harness.monkeypatch.setattr(component_files, "swap_in", slow_swap)
    installer.start_download()
    await _wait_for(entered.is_set)
    with pytest.raises(installer.InstallRefusedError):
        await installer.cancel()
    release.set()
    await installer.wait_idle()
    assert status.detect().state == "installed"


async def test_swap_busy_is_reported(harness: Harness) -> None:
    harness.publish()

    def busy(new: Path) -> None:
        raise component_files.ComponentBusyError("locked")

    harness.monkeypatch.setattr(component_files, "swap_in", busy)
    assert await harness.install() == "元件檔案正被其他程式使用,請稍後再試"
    assert harness.files() == []


async def test_error_clears_on_the_next_start(harness: Harness) -> None:
    harness.publish()
    harness.server.mode = "not_found"
    assert await harness.install() is not None
    harness.server.mode = "ok"
    installer.start_download()
    assert installer.last_error() is None
    await installer.wait_idle()


async def test_remove(harness: Harness) -> None:
    with pytest.raises(installer.NotInstalledError):
        await installer.remove()
    harness.publish()
    await harness.install()
    await service.recognize(b"a")  # 子行程開著,移除要先關掉它
    await installer.remove()
    assert status.detect().state == "not_installed"
    assert harness.files() == []


async def test_remove_is_refused_while_a_job_runs(harness: Harness) -> None:
    harness.publish()
    harness.server.mode = "stall"
    install_fake(harness.root / "ocr")
    harness.monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    installer.start_download()
    with pytest.raises(installer.InstallRefusedError):
        await installer.remove()
    await installer.cancel()
    assert harness.installed_version() == 1


async def test_remove_busy_keeps_the_component(harness: Harness) -> None:
    install_fake(harness.root / "ocr")

    def busy() -> None:
        raise component_files.ComponentBusyError("locked")

    harness.monkeypatch.setattr(component_files, "remove_installed", busy)
    with pytest.raises(installer.InstallRefusedError, match="正被其他程式使用"):
        await installer.remove()
    assert status.detect().state == "installed"
    assert service.availability().available


async def test_remove_while_recognising_waits_for_the_current_image(harness: Harness) -> None:
    """經由 `installer.remove()` 與真正的 `service`(design D10、D14「辨識中移除」)。"""
    folder = install_fake(harness.root / "ocr")
    harness.monkeypatch.setattr(
        service,
        "command_for",
        lambda found: [sys.executable, str(FAKE), "ok", "--log", harness.log, "--delay", "1"],
    )
    current = asyncio.create_task(service.recognize(b"a"))
    await _wait_for(lambda: len(logged_pids(harness.log)) == 1 and service.is_busy())
    removal = asyncio.create_task(installer.remove())
    await asyncio.sleep(0.3)
    assert not current.done() and not removal.done()
    assert (folder / "pkb-ocr.exe").is_file()
    with pytest.raises(service.OcrUnavailableError) as caught:
        await service.recognize(b"b")
    assert caught.value.code == "maintenance"
    assert (await current).width == 100
    await removal
    assert not folder.exists()
    assert len(logged_pids(harness.log)) == 1
