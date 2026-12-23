"""連結、加入、順序、解除、分界、重新解析的觸發(page-links D3~D5)。"""

import asyncio
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models import PageMark, RecordingDoc, RecordingDocRange, RecordingParse
from app.services.page_links import reconcile, service, store
from tests.unit.page_links_helpers import (
    LINES,
    MINUS,
    PLUS,
    by_second,
    marks,
    pdf,
    recording,
)
from tests.unit.vt_fixture import srt_bytes

pytestmark = pytest.mark.usefixtures("clean_db")


async def test_linking_lists_the_spoken_pages_with_the_offset(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    body = await rec.link(a)
    assert marks(body) == [(10, 30, 32, a.item_id), (20, 31, 33, a.item_id), (40, 40, 42, a.item_id)]
    assert body["ranges"] == []
    assert [d["offset"] for d in body["documents"]] == [2]


async def test_a_second_document_takes_nothing_and_both_use_their_own_offset(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    before = marks(await rec.link(a))
    body = await rec.link(b)
    assert marks(body) == before
    assert [d["document_id"] for d in body["documents"]] == [a.item_id, b.item_id]
    body = await rec.patch(by_second(body, 20)["id"], document_id=b.item_id)
    assert marks(body)[1] == (20, 31, 28, b.item_id)


async def test_reordering_moves_only_the_marks_that_follow_the_primary(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    body = await rec.link(a, b)
    await rec.patch(by_second(body, 40)["id"], pdf_page=45)
    before = marks(await rec.read())
    body = await rec.order(b, a)
    assert marks(body) == [(10, 30, 27, b.item_id), (20, 31, 28, b.item_id), (40, 43, 45, a.item_id)]
    assert marks(await rec.order(a, b)) == before  # 可逆


async def test_ranges_apply_until_the_next_one_and_clear_only_chosen_documents(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    body = await rec.link(a, b)
    await rec.patch(by_second(body, 20)["id"], document_id=b.item_id)  # 只改選
    await rec.patch(by_second(body, 40)["id"], pdf_page=45)  # 指定過頁
    later = await rec.range_from(3, 40, b)
    body = await rec.range_from(1, 20, a)
    assert [(r["from_ms"], r["document_id"]) for r in body["ranges"]] == [(20000, a.item_id), (40000, b.item_id)]
    assert marks(body) == [(10, 30, 32, a.item_id), (20, 31, 33, a.item_id), (40, 43, 45, a.item_id)]
    assert by_second(body, 20)["document_chosen"] is False
    # 移除分界:退回前一個分界或主講義
    response = await client.delete(f"{rec.url}/ranges/{later['ranges'][0]['id']}")
    assert response.status_code == 200
    assert [r["from_ms"] for r in response.json()["ranges"]] == [20000]


async def test_a_range_replaces_one_at_the_same_time(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    await rec.link(a, b)
    await rec.range_from(1, 20, b)
    body = await rec.range_from(1, 20, a)
    assert [(r["from_ms"], r["document_id"]) for r in body["ranges"]] == [(20000, a.item_id)]


async def test_unlinking_never_hands_the_pages_to_another_document(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    body = await rec.link(a, b)
    await rec.patch(by_second(body, 40)["id"], document_id=b.item_id)
    await rec.delete(by_second(body, 10)["id"])
    assert (await rec.add(2, 30, a, 7)).status_code == 200
    await rec.range_from(3, 40, b)
    body = await rec.unlink(a)
    assert marks(body) == [(40, 40, 37, b.item_id)]
    assert body["ranges"] == []
    # 更新逐字稿:先證明真的重新解析過,解除的句子仍沒有轉到乙
    await rec.update([*LINES, (50, "最後看45頁")])
    body = await rec.read()
    assert marks(body) == [(40, 40, 37, b.item_id), (50, 45, 42, b.item_id)]
    # 之後再連一份:接手原本屬於甲的自動頁次,刪除的不回來、手動的已刪掉
    c = await pdf(client, kb_dir, "丙", PLUS)
    body = await rec.link(c)
    assert marks(body) == [(20, 31, 33, c.item_id), (40, 40, 37, b.item_id), (50, 45, 42, b.item_id)]


async def test_unlinking_the_last_document_forgets_everything(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    body = await rec.link(a)
    await rec.delete(by_second(body, 10)["id"])
    assert await rec.unlink(a) == {"documents": [], "ranges": [], "marks": []}
    async with async_session_factory() as db:
        for model in (PageMark, RecordingDoc, RecordingDocRange, RecordingParse):
            assert (await db.execute(select(func.count()).select_from(model))).scalar_one() == 0, model.__name__
    assert [m[1] for m in marks(await rec.link(a))] == [30, 31, 40]


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """每次重新對照記一筆。"""
    seen: list[int] = []
    real = reconcile.reconcile

    def counting(*args: object, **kwargs: object) -> object:
        seen.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(service, "reconcile", counting)
    return seen


async def test_it_reparses_only_when_the_transcript_or_the_rule_changed(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, parses: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    await rec.read()
    await rec.read()
    assert len(parses) == 1
    await rec.update([*LINES, (50, "最後看45頁")])
    assert [m[1] for m in marks(await rec.read())] == [30, 31, 40, 45]
    assert len(parses) == 2
    monkeypatch.setattr(service, "EXTRACT_RULE", "pages/test")
    await rec.read()
    await rec.read()
    assert len(parses) == 3
    # 使用者在檔案總管直接換掉 SRT
    srt = kb_dir / "錄音-課" / "課.polished.srt"
    srt.write_bytes(srt_bytes([(10000, 10800, "改看12頁")]))
    assert [m[1] for m in marks(await rec.read())] == [12]
    assert len(parses) == 4


@pytest.mark.parametrize("content", [None, b"not an srt"], ids=["檔案不見", "壞掉"])
async def test_without_usable_cues_nothing_is_touched(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, parses: list[int], content: bytes | None
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    before = marks(await rec.link(a))
    srt = kb_dir / "錄音-課" / "課.polished.srt"
    if content is None:
        srt.unlink()
    else:
        srt.write_bytes(content)
    async with async_session_factory() as db:
        record = await db.get(RecordingParse, rec.item_id)
        assert record is not None
        digest = record.srt_sha256
    assert marks(await rec.read()) == before
    async with async_session_factory() as db:
        record = await db.get(RecordingParse, rec.item_id)
        assert record is not None and record.srt_sha256 == digest
    assert len(parses) == 1


async def test_two_requests_at_once_parse_only_once(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, parses: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    await rec.update([*LINES, (50, "最後看45頁")])
    real, entered, release = service._srt, asyncio.Event(), asyncio.Event()
    reading: list[int] = []

    async def slow_srt(*args: object) -> bytes | None:
        reading.append(1)
        entered.set()
        await release.wait()
        return await real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(service, "_srt", slow_srt)
    parses.clear()
    first = asyncio.create_task(rec.read())
    await asyncio.wait_for(entered.wait(), 10)
    second = asyncio.create_task(rec.read())

    async def second_has_arrived() -> None:
        """第二個請求不是在等鎖,就是(沒有鎖時)也走到了讀 SRT。"""
        while len(reading) < 2 and not getattr(store.links_lock(), "_waiters", None):
            await asyncio.sleep(0)

    await asyncio.wait_for(second_has_arrived(), 10)
    release.set()
    assert marks(await first) == marks(await second)
    assert len(parses) == 1
