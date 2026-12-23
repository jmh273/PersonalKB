"""更新 PDF 後,頁次與手動位移跟著同一張圖走(page-links D7)。以頁面圖的識別證明是同一張。"""

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models import PageMark
from app.services.documents import pdf_render
from app.services.page_links import store
from tests.unit.doc_helpers import STAMP_NS, import_doc, write_doc
from tests.unit.page_links_helpers import (
    ITEMS,
    MINUS,
    PLUS,
    Recording,
    by_second,
    marks,
    recording,
    set_offset,
)
from tests.unit.recognition_helpers import Stored, scan_page
from tests.unit.scan_fixture import build_pdf
from tests.unit.vt_fixture import new_category

pytestmark = pytest.mark.usefixtures("clean_db")

LINES = ((10, "看10頁"), (20, "再看20頁"))


def _pdf(labels: list[str]) -> bytes:
    """一個標籤一頁;標籤相同 = 畫面相同。"""
    return build_pdf([scan_page(label) for label in labels])


ORIGINAL = [f"p{n}" for n in range(1, 25)]


class Updating:
    def __init__(self, client: AsyncClient, source: Path, document: Stored) -> None:
        self.client, self.source, self.document = client, source, document

    def change(self, labels: list[str]) -> None:
        self.source.write_bytes(_pdf(labels))
        os.utime(self.source, ns=(STAMP_NS + 1_000_000_000, STAMP_NS + 1_000_000_000))

    async def update(self) -> Response:
        return await self.client.post(f"{ITEMS}{self.document.item_id}/update-from-source")

    async def apply(self, labels: list[str]) -> None:
        self.change(labels)
        response = await self.update()
        assert response.status_code == 200, response.text

    async def images(self, body: dict[str, Any]) -> list[str | None]:
        """每一筆頁次指到的那一張圖。"""
        data = self.document.path.read_bytes()
        pages = [m[2] for m in marks(body)]
        return [await pdf_render.page_identity(data, page) for page in pages]


async def _imported(client: AsyncClient, kb_dir: Path, tmp_path: Path, labels: list[str]) -> Updating:
    category = await new_category(client, "講義")
    data = _pdf(labels)
    source = write_doc(tmp_path / "docs", "h.pdf", data)
    item_id = await import_doc(client, tmp_path / "docs", "h.pdf", category)
    return Updating(client, source, Stored(item_id, kb_dir / "講義" / "h.pdf", data))


async def _setup(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, offset: int | None = PLUS
) -> tuple[Updating, Recording]:
    """自動的 10 頁(PDF 第 12 頁)與指定在 PDF 第 20 頁的一筆。"""
    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    rec = await recording(client, tmp_path, lines=LINES)
    if offset is not None:
        await set_offset(client, case.document, offset)
    body = await rec.link(case.document)
    await rec.patch(by_second(body, 20)["id"], pdf_page=20)
    return case, rec


@pytest.fixture
def compared(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seen: list[int] = []
    real = pdf_render.page_identity

    async def counting(data: bytes, pdf_page: int) -> str | None:
        seen.append(pdf_page)
        return await real(data, pdf_page)

    monkeypatch.setattr(pdf_render, "page_identity", counting)
    return seen


def _pages(body: dict[str, Any]) -> list[tuple[int, object]]:
    return [(m["pdf_page"], m["check_reason"]) for m in body["marks"]]


async def test_a_page_inserted_in_front_moves_both_marks_and_the_manual_offset(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, compared: list[int]
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    before = await case.images(await rec.read())
    await case.apply(["new", *ORIGINAL])
    body = await rec.read()
    assert _pages(body) == [(13, None), (21, None)]
    assert await case.images(body) == before
    assert compared, "有錄音連到它就要比對,即使沒有修正過任何文字"
    found = body["documents"][0]
    assert (found["offset"], found["offset_manual"], found["offset_check"]) == (3, True, False)


async def test_an_unknown_offset_still_follows_a_chosen_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path, offset=None)
    # 位移未知時自動值是第 20 頁,指定成別頁才算「指定過」
    await rec.patch(by_second(await rec.read(), 20)["id"], pdf_page=18)
    await case.apply(["new", *ORIGINAL])
    body = await rec.read()
    # 更新前就不知道是哪張圖的自動頁次不記;指定過頁的跟著移
    assert _pages(body) == [(10, None), (19, None)]


async def test_a_page_inserted_in_the_middle_keeps_the_images_and_asks_about_the_offset(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    before = await case.images(await rec.read())
    await case.apply([*ORIGINAL[:15], "new", *ORIGINAL[15:]])
    body = await rec.read()
    assert _pages(body) == [(12, None), (21, None)]
    assert await case.images(body) == before
    assert (body["documents"][0]["offset"], body["documents"][0]["offset_check"]) == (2, True)


async def test_a_rescan_keeps_the_offset_and_marks_everything(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    await case.apply([f"q{n}" for n in range(1, 25)])
    body = await rec.read()
    assert _pages(body) == [(12, "doc_changed"), (20, "doc_changed")]
    assert (body["documents"][0]["offset"], body["documents"][0]["offset_check"]) == (2, True)


async def test_fewer_pages_keeps_the_mark_out_of_range(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    await case.apply([*ORIGINAL[:14], "x"])
    body = await rec.read()
    last = by_second(body, 20)
    assert (last["pdf_page"], last["check_reason"], last["out_of_range"]) == (20, "doc_changed", True)


async def test_every_linked_recording_moves_and_the_other_document_does_not(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    second = await recording(client, tmp_path, "二", lines=LINES)
    await second.link(case.document)
    from tests.unit.page_links_helpers import pdf

    other = await pdf(client, kb_dir, "別份", MINUS)
    await second.link(other)
    body = await second.read()
    await second.patch(by_second(body, 20)["id"], document_id=other.item_id)
    await case.apply(["new", *ORIGINAL])
    assert [m[2] for m in marks(await rec.read())] == [13, 21]
    assert [m[2] for m in marks(await second.read())] == [13, 17]


async def test_only_a_manual_offset_is_enough_to_compare(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, compared: list[int]
) -> None:
    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    await set_offset(client, case.document, PLUS)
    await case.apply(["new", "new2", *ORIGINAL])
    assert compared
    response = await client.get(f"{ITEMS}{case.document.item_id}/linked-recordings")
    assert response.json() == {"count": 0}
    rec = await recording(client, tmp_path, lines=LINES)
    assert (await rec.link(case.document))["documents"][0]["offset"] == 4


async def test_without_links_edits_or_a_manual_offset_nothing_is_rendered(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, compared: list[int]
) -> None:
    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    await case.apply(["new", *ORIGINAL])
    assert compared == []


async def test_a_failing_commit_leaves_marks_and_offset_as_they_were(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case, rec = await _setup(client, kb_dir, tmp_path)
    before = await rec.read()
    real = store.apply_page_map

    async def apply_then_break(db: AsyncSession, *args: object) -> None:
        await real(db, *args)  # type: ignore[arg-type]

        async def fail() -> None:
            raise OSError("提交失敗")

        monkeypatch.setattr(db, "commit", fail)

    monkeypatch.setattr(store, "apply_page_map", apply_then_break)
    case.change(["new", *ORIGINAL])
    with pytest.raises(OSError, match="提交失敗"):
        await case.update()
    assert await rec.read() == before
    assert case.document.path.read_bytes() == case.document.data


async def test_a_link_made_while_pages_are_compared_is_not_missed(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    await set_offset(client, case.document, PLUS)
    rec = await recording(client, tmp_path, lines=LINES)
    real, started, release = pdf_render.page_identity, asyncio.Event(), asyncio.Event()

    async def identity(data: bytes, pdf_page: int) -> str | None:
        started.set()
        await release.wait()
        return await real(data, pdf_page)

    monkeypatch.setattr(pdf_render, "page_identity", identity)
    case.change([*ORIGINAL[:15], "new", *ORIGINAL[15:]])
    updating = asyncio.create_task(case.update())
    await asyncio.wait_for(started.wait(), 30)
    body = await asyncio.wait_for(rec.link(case.document), 30)
    await asyncio.wait_for(rec.patch(by_second(body, 20)["id"], pdf_page=20), 30)
    release.set()
    assert (await asyncio.wait_for(updating, 60)).status_code == 200
    assert [m[2] for m in marks(await rec.read())] == [12, 21]


async def test_a_link_appearing_during_an_update_that_did_not_compare_triggers_a_retry(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, compared: list[int]
) -> None:
    """開始時什麼都沒有(不比對),算新檔的計畫期間才連結:放開鎖回去比對。"""
    from app.services.documents.recognition import plan

    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    rec = await recording(client, tmp_path, lines=LINES)
    real, started, release = plan.plan_pages, asyncio.Event(), asyncio.Event()

    async def slow(data: bytes) -> plan.Plan:
        if not started.is_set():
            started.set()
            await release.wait()
        return await real(data)

    monkeypatch.setattr(plan, "plan_pages", slow)
    case.change(["new", *ORIGINAL])
    updating = asyncio.create_task(case.update())
    await asyncio.wait_for(started.wait(), 30)
    body = await asyncio.wait_for(rec.link(case.document), 30)
    await asyncio.wait_for(rec.patch(by_second(body, 20)["id"], pdf_page=18), 30)
    release.set()
    assert (await asyncio.wait_for(updating, 60)).status_code == 200
    assert compared
    assert [m[2] for m in marks(await rec.read())][1] == 19


# --- 記下的頁屬於哪一份(moved_document_id,D7)---

# 中間插一頁(在第 12 頁之前):位移推不出,靠記下的頁指到同一張圖
MIDDLE = [*ORIGINAL[:5], "new", *ORIGINAL[5:]]
MIDDLE_AGAIN = [*MIDDLE[:8], "new2", *MIDDLE[8:]]


async def _two_documents(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> tuple[Updating, Recording, Stored]:
    """甲(+2)主講義、乙(−3);甲中間插頁更新過,10 頁那筆記下甲的第 13 頁。"""
    from tests.unit.page_links_helpers import pdf

    case, rec = await _setup(client, kb_dir, tmp_path)
    other = await pdf(client, kb_dir, "別份", MINUS)
    await rec.link(other)
    await case.apply(MIDDLE)
    assert by_second(await rec.read(), 10)["pdf_page"] == 13
    return case, rec, other


async def _image(case: Updating, body: dict[str, Any], second: int) -> str | None:
    return await pdf_render.page_identity(case.document.path.read_bytes(), by_second(body, second)["pdf_page"])


async def test_switching_the_primary_away_and_back_keeps_the_image(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    before = await _image(case, await rec.read(), 10)
    body = await rec.order(other, case.document)
    assert by_second(body, 10)["pdf_page"] == 7  # 別份照它自己的位移,不用甲記下的頁
    body = await rec.order(case.document, other)
    assert by_second(body, 10)["pdf_page"] == 13
    assert await _image(case, body, 10) == before


async def test_an_update_while_the_mark_is_elsewhere_still_moves_the_remembered_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    before = await _image(case, await rec.read(), 10)
    await rec.order(other, case.document)
    await case.apply(MIDDLE_AGAIN)
    assert by_second(await rec.read(), 10)["check_reason"] is None  # 目前不屬於甲,不標
    body = await rec.order(case.document, other)
    assert by_second(body, 10)["pdf_page"] == 14
    assert await _image(case, body, 10) == before


async def test_a_remembered_page_that_vanished_while_elsewhere_is_dropped_quietly(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    await rec.order(other, case.document)
    await case.apply([*MIDDLE[:12], "gone", *MIDDLE[13:]])  # 記下的第 13 頁那一張圖沒了
    assert await _moved(rec) == (None, None)
    assert by_second(await rec.read(), 10)["check_reason"] is None


async def test_adding_and_removing_a_range_keeps_the_image(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    body = await rec.range_from(0, 10, other)
    assert by_second(body, 10)["pdf_page"] == 7
    response = await client.delete(f"{rec.url}/ranges/{body['ranges'][0]['id']}")
    assert by_second(response.json(), 10)["pdf_page"] == 13


async def test_choosing_another_document_and_back_keeps_the_image(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    mark = by_second(await rec.read(), 10)["id"]
    assert by_second(await rec.patch(mark, document_id=other.item_id), 10)["pdf_page"] == 7
    assert by_second(await rec.patch(mark, document_id=case.document.item_id), 10)["pdf_page"] == 13


async def test_updating_the_current_document_overwrites_the_remembered_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    """一筆只記一組:以目前屬於的那份為準。"""
    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    rec = await recording(client, tmp_path, lines=LINES)
    from tests.unit.page_links_helpers import pdf

    other = await pdf(client, kb_dir, "別份", MINUS)
    await set_offset(client, case.document, PLUS)
    await rec.link(other, case.document)
    mark = by_second(await rec.read(), 20)["id"]
    async with async_session_factory() as db:
        row = await db.get(PageMark, mark)
        assert row is not None
        row.moved_pdf_page, row.moved_document_id = 30, other.item_id
        await db.commit()
    await rec.patch(mark, document_id=case.document.item_id)
    await case.apply(MIDDLE)
    assert await _moved(rec, 20) == (23, case.document.item_id)


@pytest.mark.parametrize("how", ["unlink", "delete"])
async def test_losing_the_document_of_a_remembered_page_clears_both_columns_only(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, how: str
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    await rec.order(other, case.document)  # 頁次改屬乙,記下的仍是甲的頁
    assert await _moved(rec) == (13, case.document.item_id)
    if how == "unlink":
        await rec.unlink(case.document)
    else:
        assert (await client.delete(f"{ITEMS}{case.document.item_id}")).status_code == 204
    assert await _moved(rec) == (None, None)
    assert by_second(await rec.read(), 10)["pdf_page"] == 7


async def _moved(rec: Recording, second: int = 10) -> tuple[int | None, int | None]:
    async with async_session_factory() as db:
        query = select(PageMark).where(PageMark.recording_id == rec.item_id, PageMark.start_ms == second * 1000)
        row = (await db.execute(query)).scalar_one()
        return row.moved_pdf_page, row.moved_document_id


async def test_a_new_offset_drops_the_remembered_page_even_while_the_mark_is_elsewhere(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    case, rec, other = await _two_documents(client, kb_dir, tmp_path)
    await rec.order(other, case.document)
    await set_offset(client, case.document, MINUS)
    assert await _moved(rec) == (None, None)
