"""背景辨識(pdf-ocr D7、D9、D11):真實 SQLite 與算繪,OCR 用可控的假件。"""

import asyncio
import hashlib
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models import Item
from app.services.documents import pdf_render
from app.services.documents.recognition import active, plan, store, worker
from app.services.index import jobs
from app.services.ocr import service as ocr
from tests.fakes.fake_ocr import FakeOcr, box, fake_pdf, page_spec
from tests.unit.recognition_helpers import add_pdf, document, rows, set_page
from tests.unit.scan_fixture import TextPage, build_pdf


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> AsyncIterator[None]:
    yield
    await worker.stop()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOcr:
    return FakeOcr(monkeypatch)


@pytest.fixture
def kicks(monkeypatch: pytest.MonkeyPatch) -> list[list[int]]:
    seen: list[list[int]] = []
    monkeypatch.setattr(jobs, "kick", lambda ids: seen.append(sorted(ids)))
    return seen


@pytest.fixture
def naps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """不真的等:記下要睡多久,讓出一下。"""
    seen: list[float] = []

    async def nap(seconds: float) -> None:
        seen.append(seconds)
        await asyncio.sleep(0.01)

    monkeypatch.setattr(worker, "sleep", nap)
    return seen


async def _run(item_id: int) -> None:
    worker.enqueue(item_id)
    await asyncio.wait_for(worker.wait_idle(), 30)


async def _until(predicate: object, seconds: float = 10) -> None:
    async with asyncio.timeout(seconds):
        while not predicate():  # type: ignore[operator]
            await asyncio.sleep(0.005)


async def _statuses(item_id: int) -> list[str]:
    return [row.status for row in await rows(item_id)]


async def test_every_page_is_recognised_in_order_one_at_a_time_and_indexed_once(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(3), "甲")
    second = await add_pdf(kb_dir, fake_pdf(2), "乙")
    worker.enqueue(first.item_id)
    await _run(second.item_id)
    assert fake.pages() == [1, 2, 3, 1, 2]
    assert fake.max_running == 1
    found = await rows(first.item_id)
    assert [(r.status, r.text, r.engine) for r in found] == [
        ("done", f"第{n}頁辨識文字", "fake/1+layout/1") for n in (1, 2, 3)
    ]
    assert kicks == [[first.item_id], [second.item_id]]
    assert active.snapshot() == set()
    assert (await document(first.item_id)).content_sha256 != ""


async def test_a_requested_page_goes_first(kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    worker.enqueue(stored.item_id, priority_page=3)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert fake.pages() == [3, 1, 2]


async def test_resume_after_a_restart_does_not_redo_finished_pages(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    await set_page(stored.item_id, 1, status="done", text="先前的結果")
    await worker.resume()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert fake.pages() == [2, 3]
    assert (await rows(stored.item_id))[0].text == "先前的結果"


async def test_a_page_left_rendering_by_a_crash_fails_and_is_not_retried(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    await set_page(stored.item_id, 1, status="rendering")
    await worker.recover()
    await worker.resume()
    await asyncio.wait_for(worker.wait_idle(), 30)
    first = (await rows(stored.item_id))[0]
    assert (first.status, first.error_message) == ("failed", "上次處理這一頁時程式異常結束")
    assert fake.pages() == [2]


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("crashed", "辨識元件意外結束"),
        ("timeout", "辨識逾時"),
        ("bad_image", "辨識元件無法處理這一頁的圖片"),
        ("bad_reply", "辨識元件回報錯誤"),
        ("internal", "辨識元件回報錯誤"),
    ],
)
async def test_a_page_is_tried_twice_then_marked_and_the_rest_finish(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], code: str, reason: str
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    fake.always[2] = code
    await _run(stored.item_id)
    assert fake.pages() == [1, 2, 2, 3]
    found = await rows(stored.item_id)
    assert [r.status for r in found] == ["done", "failed", "done"]
    assert (found[1].error_code, found[1].error_message) == (code, reason)
    assert kicks == [[stored.item_id]]


async def test_a_single_failure_is_retried_and_succeeds(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    fake.errors[1] = ["crashed"]
    await _run(stored.item_id)
    assert await _statuses(stored.item_id) == ["done"]


async def test_a_component_that_cannot_start_stops_everything_without_failing_pages(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(3), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    fake.always = {1: "start_failed"}
    worker.enqueue(second.item_id)
    await _run(first.item_id)
    assert len(fake.calls) == worker.MAX_START_FAILURES
    assert await _statuses(first.item_id) == ["pending"] * 3
    assert await _statuses(second.item_id) == ["pending"]
    assert worker.stop_reason(first.item_id) == worker.STOP_START_FAILED
    assert active.snapshot() == set()

    fake.always = {}
    worker.retry(first.item_id)  # 使用者重試:全部接著做
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(first.item_id) == ["done"] * 3
    assert await _statuses(second.item_id) == ["done"]


@pytest.mark.parametrize("code", ["not_installed", "incompatible", "broken"])
async def test_without_a_component_it_waits_and_starts_by_itself_when_one_appears(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float], code: str
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    fake.uninstall(code)
    await _run(stored.item_id)
    assert fake.calls == [] and active.snapshot() == set()
    await _until(lambda: len(naps) >= 2)
    assert set(naps) == {worker.POLL_S}
    gate = fake.stall(1)
    fake.install()
    await asyncio.wait_for(fake.started[1].wait(), 30)
    assert active.snapshot() == {stored.item_id}  # 元件回來後,索引工作又要跳過它
    gate.set()
    await _until(lambda: len(fake.calls) == 2)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done", "done"]


async def test_an_unsupported_environment_does_not_poll(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    fake.uninstall("unsupported")
    await _run(stored.item_id)
    await asyncio.sleep(0.05)
    assert naps == [] and fake.calls == []


async def test_maintenance_waits_briefly_and_keeps_the_item_active(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    fake.uninstall("maintenance")
    worker.enqueue(stored.item_id)
    await _until(lambda: len(naps) >= 2)
    assert set(naps) == {worker.BUSY_WAIT_S}
    assert active.snapshot() == {stored.item_id} and kicks == []
    fake.install()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done"]


async def test_removing_the_component_midway_keeps_finished_pages(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    gate = fake.stall(2)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[2].wait(), 30)
    fake.uninstall()
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done", "pending", "pending"]
    fake.install()
    await _until(lambda: len(fake.calls) >= 4)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done"] * 3
    assert fake.pages().count(1) == 1


@pytest.mark.parametrize("revision_bump", [True, False], ids=["修正加版號", "只設 edited"])
async def test_a_result_that_arrives_after_the_users_text_is_dropped(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], revision_bump: bool
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    gate = fake.stall(1)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    before = (await rows(stored.item_id))[0]
    values: dict[str, object] = {"text": "使用者的文字", "edited": True, "status": "done"}
    if revision_bump:
        values["revision"] = before.revision + 1
    await set_page(stored.item_id, 1, **values)
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert (await rows(stored.item_id))[0].text == "使用者的文字"


async def test_a_result_for_a_page_that_was_reset_is_dropped_and_redone(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    gate = fake.stall(1)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    before = (await rows(stored.item_id))[0]
    await set_page(stored.item_id, 1, revision=before.revision + 1)  # 轉向、重新辨識
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert fake.pages() == [1, 1]


async def test_a_result_from_the_old_file_is_dropped_after_an_update(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    gate = fake.stall(1)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    async with async_session_factory() as db:
        found = await store.document(db, stored.item_id)
        assert found is not None
        found.file_sha256 = "0" * 64  # 更新來源換了原檔(版號不動,只靠雜湊擋)
        await db.commit()
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    first = (await rows(stored.item_id))[0]
    assert first.text is None and first.status == "pending"
    assert worker.stop_reason(stored.item_id) == worker.STOP_FILE_REPLACED


async def test_a_file_replaced_on_disk_stops_that_item_only(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(2), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    first.path.write_bytes(fake_pdf(3))
    worker.enqueue(first.item_id)
    await _run(second.item_id)
    assert worker.stop_reason(first.item_id) == worker.STOP_FILE_REPLACED
    assert await _statuses(first.item_id) == ["pending"] * 2
    assert await _statuses(second.item_id) == ["done"]


async def test_moving_the_file_midway_does_not_interrupt(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    gate = fake.stall(1)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    stored.path.rename(stored.path.with_name("改名了.pdf"))
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done"] * 3


async def test_deleting_the_item_midway_leaves_no_pages_and_the_next_one_runs(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(2), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    gate = fake.stall(1)
    worker.enqueue(first.item_id)
    worker.enqueue(second.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    async with async_session_factory() as db:
        item = await db.get(Item, first.item_id)
        await db.delete(item)
        await db.commit()
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await rows(first.item_id) == []
    assert await _statuses(second.item_id) == ["done"]


# --- D11 頁碼來源、D9 方向 ---


def _footer(number: str, width: int, height: int) -> object:
    return box(number, width / 2 - 10, height * 0.97 - 12, 20, 24)


def _tall(text: str, x: float) -> object:
    return box(text, x, 100, 24, 200)


async def _size(data: bytes, pdf_page: int, angle: int = 0) -> tuple[int, int]:
    return (await pdf_render.render_page(data, pdf_page, pdf_render.OCR_DPI, angle)).size


async def test_printed_page_numbers_leave_the_text_and_set_the_offset(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    pages = [page_spec(n) for n in range(1, 6)]
    stored = await add_pdf(kb_dir, build_pdf(pages))
    for pdf_page in (3, 4, 5):
        width, height = await _size(stored.data, pdf_page)
        printed_page = pdf_page - 2
        fake.boxes[(pdf_page, 0)] = [box("內文", 40, 200), _footer(str(printed_page), width, height)]  # type: ignore[list-item]
    await _run(stored.item_id)
    found = await rows(stored.item_id)
    assert [r.printed_page for r in found] == [None, None, 1, 2, 3]
    assert [r.text for r in found[2:]] == ["內文"] * 3
    assert (await document(stored.item_id)).page_offset == 2


@pytest.mark.parametrize("winner", [90, 270])
async def test_a_sideways_page_is_probed_and_takes_its_number_from_the_unrotated_result(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], winner: int
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    width, height = await _size(stored.data, 1)
    fake.boxes[(1, 0)] = [_tall("雜", 40), _tall("訊", 80), _footer("5", width, height)]  # type: ignore[list-item]
    loser = 270 if winner == 90 else 90
    fake.boxes[(1, winner)] = [box("橫放的內容很清楚", 40, 100)]
    fake.boxes[(1, loser)] = [box("亂", 40, 100, score=0.3)]
    await _run(stored.item_id)
    row = (await rows(stored.item_id))[0]
    assert (row.rotation, row.text, row.printed_page, row.rotation_manual) == (winner, "橫放的內容很清楚", 5, False)
    assert fake.calls == [(1, 0), (1, 90), (1, 270)]


async def test_a_manual_rotation_is_used_as_is_and_the_number_still_comes_from_zero_degrees(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, rotation=180, rotation_manual=True)
    width, height = await _size(stored.data, 1)
    fake.boxes[(1, 0)] = [_footer("5", width, height)]  # type: ignore[list-item]
    fake.boxes[(1, 180)] = [box("轉正的內容", 40, 100)]
    await _run(stored.item_id)
    row = (await rows(stored.item_id))[0]
    assert (row.rotation, row.text, row.printed_page) == (180, "轉正的內容", 5)
    assert fake.calls == [(1, 0), (1, 180)]


async def test_a_manual_rotation_reads_the_number_from_its_own_direction_when_zero_has_none(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, rotation=180, rotation_manual=True)
    width, height = await _size(stored.data, 1, 180)
    fake.boxes[(1, 0)] = [box("倒著的雜訊", 40, 100)]
    fake.boxes[(1, 180)] = [box("內文", 40, 100), _footer("7", width, height)]  # type: ignore[list-item]
    await _run(stored.item_id)
    row = (await rows(stored.item_id))[0]
    assert (row.text, row.printed_page) == ("內文", 7)


async def test_a_manual_zero_rotation_recognises_once(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, rotation=0, rotation_manual=True)
    fake.boxes[(1, 0)] = [_tall("直", 40), _tall("排", 80)]  # type: ignore[list-item]
    await _run(stored.item_id)
    assert fake.calls == [(1, 0)]


async def test_the_event_loop_keeps_serving_while_a_page_is_recognised(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    gate = fake.stall(1)
    worst = 0.0

    async def watch() -> None:
        """整段辨識期間事件迴圈最長停了多久(算繪、編碼、辨識任何一步卡住都算)。"""
        nonlocal worst
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            await asyncio.sleep(0.01)
            worst, last = max(worst, loop.time() - last), loop.time()

    watcher = asyncio.create_task(watch())
    await asyncio.sleep(0)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(fake.started[1].wait(), 30)
    response = await asyncio.wait_for(client.get("/api/v1/version"), 1)
    assert response.status_code == 200
    gate.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    watcher.cancel()
    assert worst < 1


async def test_text_layer_pages_are_never_sent_to_recognition(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    data = build_pdf([TextPage(("預算審查會議紀錄在週三舉行",)), page_spec(2)])
    stored = await add_pdf(kb_dir, data)
    await _run(stored.item_id)
    assert fake.pages() == [2]


# --- 排程的競態:用事件固定交錯,不靠時間 ---


def _hold_offset(monkeypatch: pytest.MonkeyPatch, item_id: int) -> tuple[asyncio.Event, asyncio.Event]:
    """讓「離開佇列」停在算位移的那一步(第一次),好在這段期間插入別的動作。"""
    real, hit, go = store.refresh_offset, asyncio.Event(), asyncio.Event()

    async def held(db: AsyncSession, target: int) -> None:
        if target == item_id and not hit.is_set():
            hit.set()
            await go.wait()
        await real(db, target)

    monkeypatch.setattr(store, "refresh_offset", held)
    return hit, go


async def test_another_document_queued_while_one_is_leaving_is_not_lost(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(1), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    hit, go = _hold_offset(monkeypatch, first.item_id)
    worker.enqueue(first.item_id)
    await asyncio.wait_for(hit.wait(), 30)
    worker.enqueue(second.item_id)  # 另一份此刻匯入完成
    go.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(second.item_id) == ["done"]


async def test_the_same_document_queued_again_while_leaving_is_not_dropped(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    hit, go = _hold_offset(monkeypatch, stored.item_id)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(hit.wait(), 30)
    await set_page(stored.item_id, 1, status="pending", revision=(await rows(stored.item_id))[0].revision + 1)
    worker.enqueue(stored.item_id)  # 轉向、重新辨識
    go.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(stored.item_id) == ["done"]
    assert fake.pages() == [1, 1]


async def test_a_priority_page_queued_while_another_is_leaving_still_goes_first(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(1), "甲")
    second = await add_pdf(kb_dir, fake_pdf(3), "乙")
    hit, go = _hold_offset(monkeypatch, first.item_id)
    worker.enqueue(first.item_id)
    await asyncio.wait_for(hit.wait(), 30)
    worker.enqueue(second.item_id, priority_page=3)
    go.set()
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert fake.pages() == [1, 3, 1, 2]


async def test_a_stopped_item_queued_again_stays_stopped_and_out_of_the_active_set(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(2), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    first.path.write_bytes(fake_pdf(3))
    await _run(first.item_id)
    assert worker.stop_reason(first.item_id) == worker.STOP_FILE_REPLACED
    first.path.write_bytes(first.data)
    worker.enqueue(first.item_id, priority_page=1)  # 轉向停下的項目
    await asyncio.wait_for(worker.wait_idle(), 30)
    await _run(second.item_id)
    assert active.snapshot() == set()
    assert worker.stop_reason(first.item_id) == worker.STOP_FILE_REPLACED
    assert await _statuses(first.item_id) == ["pending"] * 2
    assert await _statuses(second.item_id) == ["done"]

    worker.retry(first.item_id)  # 使用者要求再試
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert await _statuses(first.item_id) == ["done"] * 2
    assert active.snapshot() == set()


@pytest.mark.parametrize("where", ["pending_pages", "leave", "availability"])
async def test_an_error_while_scheduling_is_logged_waited_out_and_survived(
    kb_dir: Path,
    fake: FakeOcr,
    kicks: list[list[int]],
    naps: list[float],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    where: str,
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    failed = False

    def boom() -> None:
        nonlocal failed
        if not failed:
            failed = True
            raise RuntimeError("database is locked")

    if where == "pending_pages":
        real_pending = worker._pending_pages

        async def pending(item_id: int) -> list[int]:
            boom()
            return await real_pending(item_id)

        monkeypatch.setattr(worker, "_pending_pages", pending)
    elif where == "leave":
        real_offset = store.refresh_offset

        async def offset(db: AsyncSession, item_id: int) -> None:
            boom()
            await real_offset(db, item_id)

        monkeypatch.setattr(store, "refresh_offset", offset)
    worker.enqueue(stored.item_id)
    if where == "availability":  # enqueue 本身也看元件:排進去之後才換掉
        real_state = ocr.availability

        def state() -> ocr.Availability:
            boom()
            return real_state()

        monkeypatch.setattr(ocr, "availability", state)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert failed and await _statuses(stored.item_id) == ["done"] * 2
    assert naps == [worker.BUSY_WAIT_S]
    assert "database is locked" in capsys.readouterr().err


async def test_a_programming_error_while_scheduling_still_surfaces(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))

    async def pending(item_id: int) -> list[int]:
        raise AssertionError("守門")

    monkeypatch.setattr(worker, "_pending_pages", pending)
    worker.enqueue(stored.item_id)
    with pytest.raises(AssertionError, match="守門"):
        await asyncio.wait_for(worker.wait_idle(), 30)


@pytest.mark.parametrize("unreadable", [False, True], ids=["雜湊不符", "讀不到"])
async def test_a_job_that_went_stale_before_reading_the_file_does_not_stop_the_item(
    kb_dir: Path,
    fake: FakeOcr,
    kicks: list[list[int]],
    naps: list[float],
    monkeypatch: pytest.MonkeyPatch,
    unreadable: bool,
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    updated = fake_pdf(2)
    real, done = worker._job, False

    async def job(item_id: int, pdf_page: int) -> object:
        nonlocal done
        found = await real(item_id, pdf_page)
        if not done:  # 工作單開出來之後,使用者剛好完成「更新 PDF」
            done = True
            async with async_session_factory() as db:
                sha = hashlib.sha256(updated).hexdigest()
                await plan.apply_plan(db, item_id, sha, await plan.plan_pages(updated))
                await db.commit()
            stored.path.write_bytes(updated)
            worker.forget(item_id)
            worker.enqueue(item_id)
        return found

    if unreadable:
        monkeypatch.setattr(worker, "MAX_READ_FAILURES", 1)
        real_read, tries = worker._read_and_hash, 0

        def read(path: Path) -> tuple[str, bytes]:
            nonlocal tries
            tries += 1
            if tries == 1:
                raise OSError("檔案正在換")
            return real_read(path)

        monkeypatch.setattr(worker, "_read_and_hash", read)
    monkeypatch.setattr(worker, "_job", job)
    await _run(stored.item_id)
    assert worker.stop_reason(stored.item_id) is None
    assert await _statuses(stored.item_id) == ["done"] * 2


@pytest.mark.parametrize("change", ["revision", "file"])
async def test_an_unexpected_error_does_not_fail_a_page_that_was_reset_or_replaced(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    real, broke = worker._read_page, False

    async def read_page(*args: object) -> object:
        nonlocal broke
        if not broke:
            broke = True
            if change == "revision":  # 轉向、重新辨識
                await set_page(stored.item_id, 1, revision=(await rows(stored.item_id))[0].revision + 1)
            else:  # 更新來源
                async with async_session_factory() as db:
                    found = await store.document(db, stored.item_id)
                    assert found is not None
                    found.file_sha256 = "0" * 64
                    await db.commit()
            raise RuntimeError("意外")
        return await real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(worker, "_read_page", read_page)
    await _run(stored.item_id)
    row = (await rows(stored.item_id))[0]
    assert row.status == ("done" if change == "revision" else "pending")
    assert row.error_code is None


async def test_an_unexpected_error_on_an_untouched_page_still_marks_it_failed(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))

    async def read_page(*args: object) -> object:
        raise RuntimeError("意外")

    monkeypatch.setattr(worker, "_read_page", read_page)
    await _run(stored.item_id)
    row = (await rows(stored.item_id))[0]
    assert (row.status, row.error_code) == ("failed", "internal")


async def test_the_probe_decision_sees_the_low_confidence_boxes_too(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    """D9:16 個信心 ≥ 0.5 的框(7 直)加 23 個低信心直框:全部框的直框比才過半。"""
    stored = await add_pdf(kb_dir, fake_pdf(1))
    fake.boxes[(1, 0)] = [
        *[box("直", 40, 100, width=24, height=200) for _ in range(7)],
        *[box("橫", 40, 100) for _ in range(9)],
        *[box("雜", 40, 100, width=24, height=200, score=0.2) for _ in range(23)],
    ]
    await _run(stored.item_id)
    assert fake.calls == [(1, 0), (1, 90), (1, 270)]


async def _stopped_by_start_failures(kb_dir: Path, fake: FakeOcr) -> int:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    fake.always = {1: "start_failed"}
    await _run(stored.item_id)
    assert worker.stop_reason(stored.item_id) == worker.STOP_START_FAILED
    return stored.item_id


@pytest.mark.parametrize("code", ["not_installed", "incompatible", "broken", "maintenance"])
async def test_a_component_replaced_after_it_could_not_start_is_used_without_a_retry(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float], code: str
) -> None:
    item_id = await _stopped_by_start_failures(kb_dir, fake)
    fake.uninstall(code)
    fake.always = {}
    seen = len(naps)
    await _until(lambda: len(naps) >= seen + 2)
    # 維護中是暫時的;其他狀況顯示當時的原因,不再是「無法啟動」
    expected = worker.STOP_START_FAILED if code == "maintenance" else None
    assert worker.stop_reason(item_id) == expected
    assert active.snapshot() == set() and len(kicks) == 1
    fake.install()
    async with asyncio.timeout(10):
        while await _statuses(item_id) != ["done", "done"]:
            await asyncio.sleep(0.005)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert worker.stop_reason(item_id) is None and active.snapshot() == set()


async def test_an_unchanged_component_that_could_not_start_is_not_retried_by_itself(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float]
) -> None:
    item_id = await _stopped_by_start_failures(kb_dir, fake)
    calls = list(fake.calls)
    fake.always = {}  # 就算這時會成功,沒換過元件就不自己試
    await _until(lambda: len(naps) >= 5)
    assert set(naps) == {worker.POLL_S}
    assert fake.calls == calls and await _statuses(item_id) == ["pending", "pending"]
    assert worker.stop_reason(item_id) == worker.STOP_START_FAILED
    assert active.snapshot() == set() and kicks == [[item_id]]


@pytest.mark.parametrize("render_fails", [False, True])
async def test_a_crash_mark_that_could_not_be_removed_is_removed_before_the_next_step(
    kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], naps: list[float],
    monkeypatch: pytest.MonkeyPatch, render_fails: bool,
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    if render_fails:
        real_render = worker._render

        async def render(job: worker._Job, data: bytes) -> object:
            if job.pdf_page == 1:
                raise pdf_render.RenderError
            return await real_render(job, data)

        monkeypatch.setattr(worker, "_render", render)

    def fail_once(name: str) -> None:
        real = getattr(worker, name)
        left = [None]

        async def flaky(*args: object, **kwargs: object) -> object:
            if left:
                left.pop()
                raise RuntimeError("database is locked")
            return await real(*args, **kwargs)

        monkeypatch.setattr(worker, name, flaky)

    # 一般頁:拿掉標記失敗,接著標意外失敗也寫不進去;壞頁:寫失敗兩次都寫不進去
    fail_once("_write")
    if render_fails:
        real_fail = worker._fail_unexpected

        async def fail_unexpected(job: worker._Job) -> None:
            fail_once("_write")
            monkeypatch.setattr(worker, "_fail_unexpected", real_fail)
            await real_fail(job)

        monkeypatch.setattr(worker, "_fail_unexpected", fail_unexpected)
    else:
        fail_once("_unmark")
    await _run(stored.item_id)
    assert await _statuses(stored.item_id) == (["failed", "done"] if render_fails else ["done", "done"])
    assert active.snapshot() == set()
