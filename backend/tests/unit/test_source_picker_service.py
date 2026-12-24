"""選擇視窗的生命週期(import-source-picker D2)。全部用假對話框。"""

import asyncio
import threading
import time

import pytest
from httpx import AsyncClient

from app.services.source_picker import dialog, service
from tests.unit.source_picker_helpers import FakeDialog


async def _connected() -> bool:
    return False


async def _opened(fake: FakeDialog) -> None:
    assert await asyncio.to_thread(fake.opened.wait, 3), "假對話框沒有被開啟"


def _start(initial: str = "") -> "asyncio.Task[list[str]]":
    return asyncio.create_task(service.pick("documents", "files", initial, _connected))


async def _pick_once(fake: FakeDialog, paths: list[str] | None) -> list[str]:
    fake.opened.clear()
    task = _start()
    await _opened(fake)
    fake.choose(paths)
    return await asyncio.wait_for(task, 3)


async def test_the_chosen_paths_are_returned_and_the_spec_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    task = asyncio.create_task(service.pick("recordings", "folder", "D:\\錄音", _connected))
    await _opened(fake)
    fake.choose(["D:\\錄音\\會議"])
    assert await asyncio.wait_for(task, 3) == ["D:\\錄音\\會議"]
    assert fake.specs == [dialog.DialogSpec("recordings", "folder", "D:\\錄音")]
    assert fake.dismissed == 0


async def test_cancel_returns_an_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    assert await _pick_once(fake, None) == []


async def test_a_failure_is_reported_and_the_next_one_can_open(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeDialog(monkeypatch)
    fake.error = dialog.DialogError("CoCreateInstance failed (HRESULT 0x80040154)")
    with pytest.raises(service.PickerFailedError):
        await _pick_once(fake, None)
    assert "0x80040154" in capsys.readouterr().err
    fake.error = None
    assert await _pick_once(fake, ["D:\\a"]) == ["D:\\a"]


async def test_only_one_dialog_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    first = _start()
    await _opened(fake)
    with pytest.raises(service.PickerBusyError):
        await asyncio.wait_for(_start(), 3)
    assert len(fake.specs) == 1
    fake.choose(["D:\\a"])
    assert await asyncio.wait_for(first, 3) == ["D:\\a"]


async def test_disconnecting_closes_the_dialog_and_a_new_one_can_open(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    gone = False

    async def disconnected() -> bool:
        return gone

    task = asyncio.create_task(service.pick("documents", "files", "", disconnected))
    await _opened(fake)
    gone = True
    assert await asyncio.wait_for(task, 3) == []
    assert fake.dismissed >= 1 and not fake.timed_out
    assert await _pick_once(fake, ["D:\\b"]) == ["D:\\b"]


async def test_the_exit_probe_closes_the_dialog(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch)
    exiting = False
    service.set_exit_probe(lambda: exiting)
    task = _start()
    await _opened(fake)
    exiting = True
    assert await asyncio.wait_for(task, 3) == []
    assert fake.dismissed >= 1 and not fake.timed_out


async def test_dismiss_is_repeated_until_the_window_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDialog(monkeypatch, dismissals_needed=3)  # 前兩次視窗還沒出現
    service.set_exit_probe(lambda: True)
    assert await asyncio.wait_for(_start(), 3) == []
    assert fake.dismissed >= 3 and not fake.timed_out


async def test_a_cancelled_request_keeps_the_flag_until_the_window_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeDialog(monkeypatch)
    fake.ignore_dismiss = True  # 視窗還沒收掉
    task = _start()
    await _opened(fake)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(service.PickerBusyError):
        await asyncio.wait_for(_start(), 1)
    fake.ignore_dismiss = False
    for _ in range(30):  # 沒有人等的視窗會自己被關掉
        if not any(t.name == "source-picker" for t in threading.enumerate()):
            break
        await asyncio.sleep(0.1)
    assert fake.dismissed >= 1 and not fake.timed_out
    assert await _pick_once(fake, ["D:\\c"]) == ["D:\\c"]


async def test_the_window_is_brought_to_the_front_until_it_succeeds_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeDialog(monkeypatch)
    fake.front_after = 3  # 前兩次視窗還沒出現
    task = _start()
    await _opened(fake)
    await asyncio.sleep(0.8)
    fake.choose(None)
    await asyncio.wait_for(task, 3)
    assert fake.fronted == 3


async def test_the_event_loop_stays_responsive_while_the_dialog_is_open(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDialog(monkeypatch)
    started = time.monotonic()
    task = _start()
    await asyncio.sleep(0.05)
    response = await asyncio.wait_for(client.get("/api/v1/version"), 1)
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    assert elapsed < 1, f"/version 花了 {elapsed:.2f} 秒:事件迴圈被對話框卡住"
    fake.choose(None)
    await asyncio.wait_for(task, 3)
