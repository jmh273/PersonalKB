"""位移:設定、清空、確認(page-links D3、D7)。"""

from pathlib import Path

import pytest
from httpx import AsyncClient

from app.database import async_session_factory
from app.models import PageMark, PdfDocument
from tests.unit.page_links_helpers import (
    MINUS,
    PLUS,
    by_second,
    marks,
    pdf,
    recording,
    set_offset,
)
from tests.unit.recognition_helpers import document, set_page

pytestmark = pytest.mark.usefixtures("clean_db")


async def _flag(item_id: int, **values: object) -> None:
    async with async_session_factory() as db:
        found = await db.get(PdfDocument, item_id)
        assert found is not None
        for key, value in values.items():
            setattr(found, key, value)
        await db.commit()


async def test_changing_the_offset_converts_every_recording_but_not_chosen_pages(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    first, second = await recording(client, tmp_path, "一"), await recording(client, tmp_path, "二")
    a = await pdf(client, kb_dir, "甲", PLUS)
    body = await first.link(a)
    await second.link(a)
    await first.patch(by_second(body, 40)["id"], pdf_page=45)  # 印刷 43
    body = await first.read()
    assert marks(body)[2] == (40, 43, 45, a.item_id)
    assert body["documents"][0]["other_recordings"] == 1
    await set_offset(client, a, MINUS)
    assert [m[1:3] for m in marks(await first.read())] == [(30, 27), (31, 28), (48, 45)]
    assert [m[1:3] for m in marks(await second.read())] == [(30, 27), (31, 28), (40, 37)]


async def test_clearing_the_offset_goes_back_to_the_counted_one(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲")
    for page in (5, 6, 7):
        await set_page(a.item_id, page, printed_page=page - PLUS)
    await set_offset(client, a, 5)
    body = await rec.link(a)
    assert (body["documents"][0]["offset"], body["documents"][0]["offset_manual"]) == (5, True)
    assert marks(body)[0][1:3] == (30, 35)
    await set_offset(client, a, None)
    body = await rec.read()
    assert (body["documents"][0]["offset"], body["documents"][0]["offset_manual"]) == (PLUS, False)
    assert marks(body)[0][1:3] == (30, 32)


async def test_confirming_an_unknown_offset_makes_zero_manual(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲")
    body = await rec.link(a)
    assert body["documents"][0]["offset"] is None
    assert marks(body)[0][1:3] == (30, 30)  # 未知時以 0 換算
    await set_offset(client, a, 0)
    found = await document(a.item_id)
    assert (found.page_offset, found.page_offset_manual) == (0, True)


async def _moved(item_id: int) -> list[int | None]:
    async with async_session_factory() as db:
        from sqlalchemy import select

        query = select(PageMark).where(PageMark.recording_id == item_id).order_by(PageMark.start_ms)
        return [m.moved_pdf_page for m in (await db.execute(query)).scalars()]


async def test_a_new_value_drops_remembered_pages_but_confirming_the_same_one_keeps_them(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    body = await rec.link(a)
    async with async_session_factory() as db:
        row = await db.get(PageMark, by_second(body, 10)["id"])
        assert row is not None
        row.moved_pdf_page, row.moved_document_id = 35, a.item_id
        await db.commit()
    await _flag(a.item_id, page_offset_check=True)
    assert (await rec.read())["documents"][0]["offset_check"] is True
    await set_offset(client, a, PLUS)  # 按確認:值沒變
    body = await rec.read()
    assert body["documents"][0]["offset_check"] is False
    assert marks(body)[0][1:3] == (30, 35)
    await set_offset(client, a, MINUS)
    assert await _moved(rec.item_id) == [None, None, None]
    assert marks(await rec.read())[0][1:3] == (30, 27)


async def test_offset_errors(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲")
    for value in (10000, -10000):
        response = await client.put(f"/api/v1/items/{a.item_id}/page-offset", json={"offset": value})
        assert response.status_code == 422 and isinstance(response.json()["detail"], str)
    assert (await document(a.item_id)).page_offset is None
    for item_id in (rec.item_id, 999999):
        response = await client.put(f"/api/v1/items/{item_id}/page-offset", json={"offset": 1})
        assert response.status_code == 404
