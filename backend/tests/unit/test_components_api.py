"""元件端點(design D11):每個端點、狀態碼與回應形狀;啟動回復。

預期值一律寫字面值:這是跨前後端的契約。
"""

import asyncio
import hashlib
import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.services.components import component_files, installer, pins, status
from app.services.ocr import service
from app.version import DATA_DIR_ENV
from tests.fakes.components import build_zip, install_fake
from tests.fakes.download_server import DownloadServer
from tests.fakes.processes import logged_pids, wait_gone

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_component.py"
BASE = "/api/v1/components"


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(status, "PLATFORM", "win32")
    monkeypatch.setattr(pins, "OCR_PIN", None)
    log = str(tmp_path / "pids.log")
    monkeypatch.setattr(
        service, "command_for", lambda folder: [sys.executable, str(FAKE), "ok", "--log", log]
    )
    yield
    service.reset()
    assert wait_gone(logged_pids(log)) == [], "殘留子行程"


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[DownloadServer]:
    fake = DownloadServer()
    fake.payload = build_zip(tmp_path / "served.zip").read_bytes()
    monkeypatch.setattr(pins, "DOWNLOAD_BASE", fake.base)
    pin = pins.ComponentPin(1, hashlib.sha256(fake.payload).hexdigest(), len(fake.payload))
    monkeypatch.setattr(pins, "OCR_PIN", pin)
    yield fake
    fake.close()


def _pin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pins, "OCR_PIN", pins.ComponentPin(1, "0123456789abcdef" * 4, 110519214))


async def _read(client: AsyncClient) -> dict[str, object]:
    response = await client.get(f"{BASE}/")
    assert response.status_code == 200
    [component] = response.json()
    return dict(component)


def _expected(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "ocr",
        "name": "PDF 文字辨識",
        "state": "not_installed",
        "installed_version": None,
        "action": "install",
        "available": True,
        "download_bytes": 110519214,
        "reason": None,
        "error": None,
        "job": None,
    }
    return {**base, **changes}


async def test_not_installed(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin(monkeypatch)
    assert await _read(client) == _expected()


async def test_not_offered_keeps_a_disabled_download_button(client: AsyncClient) -> None:
    assert await _read(client) == _expected(
        state="not_installed", action="install", available=False, download_bytes=None, reason="尚未提供下載"
    )


async def test_unsupported_keeps_a_disabled_download_button(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pin(monkeypatch)
    monkeypatch.setattr(status, "PLATFORM", "linux")
    assert await _read(client) == _expected(
        state="unsupported", action="install", available=False, reason="只支援 Windows 版"
    )


@pytest.mark.parametrize(("pinned", "platform", "available"), [(True, "win32", True), (False, "win32", False)])
async def test_broken_offers_download(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    pinned: bool,
    platform: str,
    available: bool,
) -> None:
    if pinned:
        _pin(monkeypatch)
    monkeypatch.setattr(status, "PLATFORM", platform)
    (tmp_path / "ocr").mkdir()
    assert await _read(client) == _expected(
        state="broken",
        action="install",
        available=available,
        download_bytes=110519214 if pinned else None,
        reason="元件檔案不完整,請重新下載",
    )


async def test_installed_and_incompatible(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pin(monkeypatch)
    install_fake(tmp_path / "ocr")
    assert await _read(client) == _expected(
        state="installed", installed_version=1, action=None, available=False
    )
    monkeypatch.setattr(pins, "MIN_COMPONENT_VERSION", 2)
    assert await _read(client) == _expected(
        state="incompatible",
        installed_version=1,
        action="update",
        reason="這個版本的程式需要較新的元件,請按「更新」",
    )


async def _finish(client: AsyncClient) -> dict[str, object]:
    async with asyncio.timeout(30):
        while (component := await _read(client))["job"] is not None:
            await asyncio.sleep(0.05)
    return component


async def test_download_then_remove(client: AsyncClient, server: DownloadServer) -> None:
    started = await client.put(f"{BASE}/ocr")
    assert started.status_code == 202
    assert started.json()["job"] == {
        "phase": "downloading",
        "done_bytes": 0,
        "total_bytes": len(server.payload),
    }
    assert started.json()["available"] is False
    done = await _finish(client)
    assert (done["state"], done["installed_version"], done["error"]) == ("installed", 1, None)
    again = await client.put(f"{BASE}/ocr")
    assert (again.status_code, again.json()) == (409, {"detail": "已安裝,不需要下載"})
    removed = await client.delete(f"{BASE}/ocr")
    assert removed.status_code == 200
    assert removed.json()["state"] == "not_installed"
    assert not component_files.install_dir().exists()


async def test_busy_job_and_cancel(client: AsyncClient, server: DownloadServer) -> None:
    server.mode = "stall"
    assert (await client.put(f"{BASE}/ocr")).status_code == 202
    second = await client.put(f"{BASE}/ocr")
    assert (second.status_code, second.json()) == (409, {"detail": "正在下載中,請等它完成或先取消"})
    cancelled = await client.delete(f"{BASE}/ocr/job")
    assert cancelled.status_code == 200
    assert (cancelled.json()["job"], cancelled.json()["error"]) == (None, None)
    assert (cancelled.json()["state"], cancelled.json()["available"]) == ("not_installed", True)
    assert (await client.delete(f"{BASE}/ocr/job")).status_code == 200  # 沒有工作時不變


async def test_remove_while_a_job_runs_is_409(client: AsyncClient, server: DownloadServer) -> None:
    server.mode = "stall"
    await client.put(f"{BASE}/ocr")
    refused = await client.delete(f"{BASE}/ocr")
    assert (refused.status_code, refused.json()) == (409, {"detail": "下載或安裝進行中,無法移除"})
    await installer.cancel()


async def test_failure_is_reported_on_the_row(client: AsyncClient, server: DownloadServer) -> None:
    server.mode = "not_found"
    await client.put(f"{BASE}/ocr")
    failed = await _finish(client)
    assert failed["error"] == "下載位置沒有回應正確的檔案,請稍後再試"
    assert (failed["state"], failed["action"], failed["available"]) == ("not_installed", "install", True)


@pytest.mark.parametrize(
    ("platform", "detail"), [("win32", "尚未提供下載"), ("linux", "只支援 Windows 版")]
)
async def test_refused_download_is_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, platform: str, detail: str
) -> None:
    monkeypatch.setattr(status, "PLATFORM", platform)
    response = await client.put(f"{BASE}/ocr")
    assert (response.status_code, response.json()) == (409, {"detail": detail})


async def test_remove_nothing_is_404(client: AsyncClient) -> None:
    response = await client.delete(f"{BASE}/ocr")
    assert (response.status_code, response.json()) == (404, {"detail": "沒有安裝元件"})


async def test_remove_busy_and_cancel_during_swap_are_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_fake(tmp_path / "ocr")

    def busy() -> None:
        raise component_files.ComponentBusyError("locked")

    monkeypatch.setattr(component_files, "remove_installed", busy)
    response = await client.delete(f"{BASE}/ocr")
    assert (response.status_code, response.json()) == (409, {"detail": "元件檔案正被其他程式使用,請稍後再試"})

    async def committing() -> None:
        raise installer.InstallRefusedError("正在完成安裝,無法取消")

    monkeypatch.setattr(installer, "cancel", committing)
    response = await client.delete(f"{BASE}/ocr/job")
    assert (response.status_code, response.json()) == (409, {"detail": "正在完成安裝,無法取消"})


async def test_simple_requests_cannot_start_a_download(client: AsyncClient, server: DownloadServer) -> None:
    """POST 是瀏覽器的簡單請求(不經預檢),不可以是任何元件端點。"""
    assert (await client.post(f"{BASE}/ocr")).status_code == 405
    assert server.requests == []


async def test_reading_never_connects_out(client: AsyncClient, server: DownloadServer) -> None:
    await _read(client)
    assert server.requests == []


def test_startup_recovers_the_component_folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = Path(__file__).resolve().parents[2] / "__main__.py"
    spec = importlib.util.spec_from_file_location("entrypoint_components", path)
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    (tmp_path / "ocr-old").mkdir()
    (tmp_path / "ocr-old" / "marker").write_text("old", encoding="utf-8")
    (tmp_path / "ocr-work").mkdir()
    states: list[tuple[bool, bool]] = []

    def bind(*args: object) -> list[object]:
        states.append(((tmp_path / "ocr" / "marker").is_file(), (tmp_path / "ocr-work").exists()))
        return []

    def run(*args: object) -> int:
        states.append(((tmp_path / "ocr" / "marker").is_file(), (tmp_path / "ocr-work").exists()))
        return 0

    monkeypatch.setattr(entry, "open_listen_sockets", bind)
    monkeypatch.setattr(entry, "run_server", run)
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: None)
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert states == [(False, True), (True, False)]  # 綁定時還沒動,執行伺服器時已回復


def test_startup_recovery_failure_does_not_block(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = Path(__file__).resolve().parents[2] / "__main__.py"
    spec = importlib.util.spec_from_file_location("entrypoint_components", path)
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)

    def explode() -> list[str]:
        raise OSError("disk gone")

    monkeypatch.setattr(component_files, "recover", explode)
    entry.recover_components()
    assert "[components recover] failed: disk gone" in capsys.readouterr().err
