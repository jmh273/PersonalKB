"""頁資料寫入(pdf-ocr D4):雜湊跟著內容走,同時寫入不互相蓋掉。"""

import asyncio
from pathlib import Path

import pytest

from app.database import async_session_factory
from app.services.documents.recognition import store
from tests.unit.recognition_helpers import add_pdf, document, rows, scanned_pdf


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def _write(item_id: int, pdf_page: int, text: str) -> None:
    async with store.pages_lock(), async_session_factory() as db:
        row = await store.page(db, item_id, pdf_page)
        assert row is not None
        row.text = text
        await asyncio.sleep(0)
        await store.refresh_hash(db, item_id)
        await asyncio.sleep(0)
        await db.commit()


async def _recomputed(item_id: int) -> str:
    return store.content_sha256(store.stored_texts(await rows(item_id)))


async def test_the_hash_follows_the_stored_text(kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, scanned_pdf(3))
    await _write(stored.item_id, 2, "甲")
    assert (await document(stored.item_id)).content_sha256 == store.content_sha256({2: "甲"})


async def test_concurrent_writes_leave_the_hash_of_both(kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, scanned_pdf(3))
    await asyncio.gather(_write(stored.item_id, 2, "辨識"), _write(stored.item_id, 3, "修正"))
    assert (await document(stored.item_id)).content_sha256 == await _recomputed(stored.item_id)
    assert (await document(stored.item_id)).content_sha256 == store.content_sha256({2: "辨識", 3: "修正"})


async def test_offset_is_voted_from_printed_pages_and_a_manual_one_is_kept(kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, scanned_pdf(5))
    async with async_session_factory() as db:
        for row in await store.pages(db, stored.item_id):
            row.printed_page = row.pdf_page - 2 if row.pdf_page > 2 else None
        await store.refresh_offset(db, stored.item_id)
        await db.commit()
    assert (await document(stored.item_id)).page_offset == 2
    async with async_session_factory() as db:
        found = await store.document(db, stored.item_id)
        assert found is not None
        found.page_offset, found.page_offset_manual = -3, True
        await store.refresh_offset(db, stored.item_id)
        await db.commit()
    assert (await document(stored.item_id)).page_offset == -3
