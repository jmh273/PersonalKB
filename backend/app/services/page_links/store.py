"""頁次連結資料表的讀寫(page-links D4、D7)。只碰資料庫、不提交。

🔴 寫入持有 `links_lock()`;取鎖順序固定 `kb_lock` → `pages_lock` → `links_lock`。
`moved_pdf_page` 是 `moved_document_id` 那一份裡的頁:頁次改屬別份時留著不用(改回來仍是同一張圖),
該 PDF 更新時跟著移動;解除連結、使用者改位移時兩欄一起清。
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from weakref import WeakKeyDictionary

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PageMark, PdfDocument, RecordingDoc, RecordingDocRange, RecordingParse
from app.services.page_links.offset_shift import shifted_offset
from app.services.page_links.resolve import document_of
from app.services.page_links.types import (
    CHECK_CORRECTED,
    CHECK_DOC_CHANGED,
    ORIGIN_MANUAL,
    STATE_ACTIVE,
    STATE_DETACHED,
    DocPages,
    Mark,
    Range,
)

_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()

_MARK_FIELDS = [f.name for f in fields(Mark) if f.name != "id"]


def links_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _locks[loop] = lock
    return lock


@dataclass
class Links:
    documents: list[int]  # 第一份是主講義
    ranges: list[Range]
    marks: list[Mark]

    def document_of(self, mark: Mark) -> int:
        return document_of(mark, self.ranges, self.documents[0])


async def document_ids(db: AsyncSession, recording_id: int) -> list[int]:
    query = (
        select(RecordingDoc.document_id)
        .where(RecordingDoc.recording_id == recording_id)
        .order_by(RecordingDoc.sort_order, RecordingDoc.document_id)
    )
    return [int(i) for i in (await db.execute(query)).scalars()]


async def linked_recordings(db: AsyncSession, document_id: int) -> list[int]:
    query = select(RecordingDoc.recording_id).where(RecordingDoc.document_id == document_id)
    return [int(i) for i in (await db.execute(query)).scalars()]


async def _mark_rows(db: AsyncSession, recording_id: int) -> list[PageMark]:
    query = select(PageMark).where(PageMark.recording_id == recording_id).order_by(PageMark.id)
    return list((await db.execute(query.execution_options(populate_existing=True))).scalars())


async def _range_rows(db: AsyncSession, recording_id: int) -> list[RecordingDocRange]:
    query = (
        select(RecordingDocRange)
        .where(RecordingDocRange.recording_id == recording_id)
        .order_by(RecordingDocRange.from_ms)
    )
    return list((await db.execute(query.execution_options(populate_existing=True))).scalars())


async def load(db: AsyncSession, recording_id: int) -> Links:
    marks = [
        Mark(row.id, **{name: getattr(row, name) for name in _MARK_FIELDS})
        for row in await _mark_rows(db, recording_id)
    ]
    ranges = [
        Range(r.id, r.document_id, r.from_ms, r.cue_text, r.check_reason, r.cue_repeats, r.cue_index)
        for r in await _range_rows(db, recording_id)
    ]
    return Links(await document_ids(db, recording_id), ranges, marks)


async def save(db: AsyncSession, recording_id: int, marks: Sequence[Mark], ranges: Sequence[Range]) -> None:
    """讓資料表等於這一組列:有 id 的更新、沒有的新增、不在裡面的刪掉。"""
    rows = {row.id: row for row in await _mark_rows(db, recording_id)}
    for mark in marks:
        values = asdict(mark)
        row = rows.pop(values.pop("id"), None)
        if row is None:
            db.add(PageMark(recording_id=recording_id, **values))
            continue
        for name, value in values.items():
            setattr(row, name, value)
    for row in rows.values():
        await db.delete(row)
    # 分界有 (錄音, 時間) 唯一限制:整批換掉,時間互換時不會暫時相撞
    await db.execute(delete(RecordingDocRange).where(RecordingDocRange.recording_id == recording_id))
    for old in await _range_identities(db, ranges):
        db.expunge(old)
    for item in ranges:
        values = asdict(item)
        if values["id"] is None:
            del values["id"]
        db.add(RecordingDocRange(recording_id=recording_id, **values))
    await db.flush()


async def _range_identities(db: AsyncSession, ranges: Sequence[Range]) -> list[RecordingDocRange]:
    """工作階段裡還記著、即將以同一個 id 重新插入的舊物件。"""
    ids = {r.id for r in ranges}
    return [o for o in list(db.identity_map.values()) if isinstance(o, RecordingDocRange) and o.id in ids]


def forget_moved(mark: Mark) -> None:
    mark.moved_pdf_page = mark.moved_document_id = None


async def document_pages(db: AsyncSession, ids: Sequence[int]) -> dict[int, DocPages]:
    found: dict[int, DocPages] = {}
    for document_id in ids:
        row = await db.get(PdfDocument, document_id, populate_existing=True)
        found[document_id] = DocPages(None, 0) if row is None else DocPages(row.page_offset, row.page_count)
    return found


async def _forget_recording(db: AsyncSession, recording_id: int) -> None:
    for model in (PageMark, RecordingDocRange, RecordingDoc, RecordingParse):
        await db.execute(delete(model).where(model.recording_id == recording_id))


def _detach(mark: Mark) -> None:
    mark.document_id = mark.pdf_page = None
    forget_moved(mark)
    if mark.state == STATE_ACTIVE:
        mark.state = STATE_DETACHED
    if mark.check_reason != CHECK_CORRECTED:
        mark.check_reason = None


async def remove_link(db: AsyncSession, recording_id: int, document_id: int) -> None:
    """解除一份(D4)。它的頁次不可轉到別份:手動的刪掉,自動的留下記號。"""
    old = await load(db, recording_id)
    remaining = [i for i in old.documents if i != document_id]
    if not remaining:
        await _forget_recording(db, recording_id)
        return
    new = await load(db, recording_id)
    belonging = {mark.id for mark in old.marks if old.document_of(mark) == document_id}
    new.marks = [m for m in new.marks if not (m.id in belonging and m.origin == ORIGIN_MANUAL)]
    for mark in new.marks:
        if mark.id in belonging:
            _detach(mark)
        if mark.moved_document_id == document_id:
            forget_moved(mark)
    new.documents = remaining
    new.ranges = [r for r in new.ranges if r.document_id != document_id] if len(remaining) > 1 else []
    await db.execute(
        delete(RecordingDoc).where(
            RecordingDoc.recording_id == recording_id, RecordingDoc.document_id == document_id
        )
    )
    await save(db, recording_id, new.marks, new.ranges)


@dataclass(frozen=True)
class OldPdf:
    """更新前的位移與頁數。"""

    offset: int | None
    manual: bool
    page_count: int


def _move_chosen(mark: Mark, mapping: Mapping[int, int], page_count: int) -> None:
    """指定過頁的:跟著同一張圖;圖沒了就原地不動、要使用者看。"""
    assert mark.pdf_page is not None
    if mark.pdf_page in mapping:
        mark.pdf_page = mapping[mark.pdf_page]
    elif 1 <= mark.pdf_page <= page_count:  # 原本就超出範圍的,不是這次更新改掉的
        mark.check_reason = CHECK_DOC_CHANGED


def _move_auto(
    mark: Mark, document_id: int, mapping: Mapping[int, int], old: OldPdf, *, belongs: bool
) -> None:
    """自動頁次記下的圖。`belongs`:目前屬於更新的這一份。

    一筆只記一組:目前屬於這份、記的卻是別份時,以這份為準覆寫;這份那一張圖不見了則沒有可覆寫的,別份的留著。
    """
    if mark.moved_document_id == document_id:
        assert mark.moved_pdf_page is not None
        old_page = mark.moved_pdf_page
    elif belongs and old.offset is not None and mark.spoken_page is not None:
        old_page = mark.spoken_page + old.offset
    else:
        return  # 和這份無關,或更新前就不知道是哪一張圖:之後算出位移才能正常換算
    new_page = mapping.get(old_page)
    if new_page is not None:
        mark.moved_pdf_page, mark.moved_document_id = new_page, document_id
        return
    if mark.moved_document_id == document_id:
        forget_moved(mark)
    if belongs and 1 <= old_page <= old.page_count:
        mark.check_reason = CHECK_DOC_CHANGED


async def apply_page_map(
    db: AsyncSession, document_id: int, mapping: Mapping[int, int], old: OldPdf
) -> None:
    """PDF 換了內容:頁次跟著同一張圖走;手動位移只在推得出來時調整(D7)。"""
    for recording_id in await linked_recordings(db, document_id):
        links = await load(db, recording_id)
        for mark in links.marks:
            belongs = mark.state == STATE_ACTIVE and links.document_of(mark) == document_id
            if belongs and mark.pdf_page is not None:
                _move_chosen(mark, mapping, old.page_count)
            # 記下的圖不論目前屬於哪一份都要跟著移(D7);指定過頁的不因它被標記
            _move_auto(mark, document_id, mapping, old, belongs=belongs and mark.pdf_page is None)
        await save(db, recording_id, links.marks, links.ranges)
    if old.manual and old.offset is not None:
        row = await db.get(PdfDocument, document_id)
        assert row is not None
        shifted = shifted_offset(mapping, old.offset, old.page_count)
        if shifted is None:
            row.page_offset_check = True
        else:
            row.page_offset = shifted
