"""PDF 頁資料的讀寫(pdf-ocr D1、D4)。

🔴 寫入任何一頁文字與更新 `content_sha256` 在同一個交易,並持有 `pages_lock()`:同時寫入時(辨識寫入與
使用者儲存)「讀全部頁再算雜湊」會互相蓋掉。取鎖順序固定 `kb_lock` → `pages_lock`;辨識工作不拿 `kb_lock`。
"""

import asyncio
import hashlib
import json
from collections.abc import Mapping, Sequence
from weakref import WeakKeyDictionary

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DocPage, PdfDocument
from app.services.documents.page_numbers import vote_offset

UNFINISHED = ("pending", "rendering", "failed")

_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def pages_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _locks[loop] = lock
    return lock


def content_sha256(stored: Mapping[int, str]) -> str:
    """已存文字的雜湊(依頁序的 `[[pdf_page, text], …]`);沒有任何已存文字為空字串。

    用內容而不用遞增版本:重新辨識得到相同結果時,索引指紋不變、不重算向量。
    """
    if not stored:
        return ""
    payload = json.dumps(sorted(stored.items()), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def stored_texts(pages: Sequence[DocPage]) -> dict[int, str]:
    return {page.pdf_page: page.text for page in pages if page.text is not None}


async def document(db: AsyncSession, item_id: int) -> PdfDocument | None:
    return await db.get(PdfDocument, item_id, populate_existing=True)


async def pages(db: AsyncSession, item_id: int) -> list[DocPage]:
    query = select(DocPage).where(DocPage.item_id == item_id).order_by(DocPage.pdf_page)
    return list((await db.execute(query.execution_options(populate_existing=True))).scalars())


async def page(db: AsyncSession, item_id: int, pdf_page: int) -> DocPage | None:
    if not 0 < pdf_page < 2**63:  # 超出 SQLite 整數範圍的頁碼一定不存在,綁定參數會直接丟例外
        return None
    query = select(DocPage).where(DocPage.item_id == item_id, DocPage.pdf_page == pdf_page)
    return (await db.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def delete_pages(db: AsyncSession, item_id: int) -> None:
    await db.execute(delete(DocPage).where(DocPage.item_id == item_id))


async def refresh_hash(db: AsyncSession, item_id: int) -> None:
    """依目前(含本交易尚未提交的)頁文字重算 `content_sha256`。呼叫端持有 `pages_lock`。"""
    await db.flush()
    found = await document(db, item_id)
    if found is None:
        return
    query = select(DocPage.pdf_page, DocPage.text).where(
        DocPage.item_id == item_id, DocPage.text.is_not(None)
    )
    rows = (await db.execute(query)).all()
    found.content_sha256 = content_sha256({int(number): str(text) for number, text in rows})


async def refresh_offset(db: AsyncSession, item_id: int) -> None:
    """重新投票決定位移;使用者指定過的不覆蓋。"""
    found = await document(db, item_id)
    if found is None or found.page_offset_manual:
        return
    found.page_offset = vote_offset((p.pdf_page, p.printed_page) for p in await pages(db, item_id))


async def unfinished_item_ids(db: AsyncSession) -> set[int]:
    """還有未完成頁(待辨識、辨識中、失敗)的項目。"""
    query = select(DocPage.item_id).where(DocPage.status.in_(UNFINISHED)).distinct()
    return set((await db.execute(query)).scalars())


async def pending_item_ids(db: AsyncSession) -> list[int]:
    """有待辨識頁的項目,依加入順序。"""
    query = select(DocPage.item_id).where(DocPage.status == "pending").distinct().order_by(DocPage.item_id)
    return list((await db.execute(query)).scalars())


async def edited_page_counts(db: AsyncSession, item_ids: Sequence[int]) -> dict[int, int]:
    query = (
        select(DocPage.item_id, func.count())
        .where(DocPage.item_id.in_(item_ids), DocPage.edited)
        .group_by(DocPage.item_id)
    )
    return {int(item_id): int(count) for item_id, count in (await db.execute(query)).all()}
