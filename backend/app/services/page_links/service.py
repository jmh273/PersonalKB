"""頁次連結的動作(page-links D3~D8)。不碰 FastAPI。

🔴 取鎖順序固定 `kb_lock` → `pages_lock` → `links_lock`;抽取 PDF 這類慢工作不持鎖,寫入前在鎖內重查。
"""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item, PdfDocument, RecordingDoc, RecordingParse
from app.schemas.page_links import LinkedDocument, PageLinksRead, PageMarkRead, PageRange
from app.services.documents.recognition import active
from app.services.documents.recognition import service as recognition
from app.services.documents.recognition import store as page_store
from app.services.library import layout, transcripts
from app.services.library.cues import parse_cues
from app.services.library.errors import ConflictError, NotFoundError, OutOfRangeError
from app.services.library.locks import kb_lock
from app.services.library.roles import ROLE_POLISHED_SRT
from app.services.page_links import store
from app.services.page_links.extract import EXTRACT_RULE, extract_pages
from app.services.page_links.reconcile import reconcile, repeats
from app.services.page_links.resolve import auto_pdf_page, default_document, order_key, resolve
from app.services.page_links.types import (
    CHECK_CORRECTED,
    CHECK_CUE_MISSING,
    ORIGIN_AUTO,
    ORIGIN_MANUAL,
    STATE_ACTIVE,
    STATE_DELETED,
    STATE_DETACHED,
    Mark,
    Range,
    Sentence,
)

MAX_OFFSET = 9999

REASON_NOT_RECORDING = "找不到這筆錄音"
REASON_NO_CUES = "這筆錄音沒有逐句時間"
REASON_NOT_PDF = "只能連結 PDF"
REASON_ALREADY_LINKED = "這份 PDF 已經連結"
REASON_NOT_LINKED = "這筆錄音沒有連結這份 PDF"
REASON_ORDER = "清單和目前連結的講義不同,請重新整理"
REASON_STALE_CUE = "這一句和目前的逐字稿不符,請重新整理"
REASON_NO_MARK = "找不到這筆頁次"
REASON_NO_RANGE = "找不到這個分界"


async def _recording(db: AsyncSession, item_id: int) -> Item:
    item = await db.get(Item, item_id, populate_existing=True)
    if item is None or item.kind != "recording":
        raise NotFoundError(REASON_NOT_RECORDING)
    return item


async def _pdf_item(db: AsyncSession, item_id: int) -> Item:
    item = await db.get(Item, item_id, populate_existing=True)
    if item is None or item.doc_type != "pdf":
        raise NotFoundError("找不到這份 PDF")
    return item


# --- 解析(D5、D6)---


async def _srt(db: AsyncSession, item: Item) -> bytes | None:
    if ROLE_POLISHED_SRT not in {file.role for file in item.files}:
        return None
    category = await db.get(Category, item.category_id)
    if category is None:
        return None
    path = layout.item_file_path(category.name, item.title, ROLE_POLISHED_SRT)
    try:
        return await asyncio.to_thread(path.read_bytes)
    except OSError:
        return None


async def _cues(db: AsyncSession, item: Item) -> list[transcripts.Cue] | None:
    data = await _srt(db, item)
    return None if data is None else parse_cues(data)


def _sentences(cues: Sequence[transcripts.Cue]) -> list[Sentence]:
    sentences = []
    for index, cue in enumerate(cues):
        found = extract_pages(cue.text)
        sentences.append(Sentence(index, cue.start_ms, cue.text, tuple(found.pages), found.corrected))
    return sentences


async def _parse(db: AsyncSession, item: Item) -> None:
    """逐字稿或規則變了就重新對照。呼叫端持有 `links_lock` 並負責提交。

    沒有可用的逐句資料時不對照、不更新雜湊、什麼都不刪。
    """
    links = await store.load(db, item.id)
    data = await _srt(db, item) if links.documents else None
    if data is None:
        return
    digest = hashlib.sha256(data).hexdigest()
    record = await db.get(RecordingParse, item.id, populate_existing=True)
    if record is not None and (record.srt_sha256, record.rule) == (digest, EXTRACT_RULE):
        return
    cues = parse_cues(data)
    if cues is None:
        return
    docs = await store.document_pages(db, links.documents)

    def place(mark: Mark) -> tuple[int, int]:
        found = resolve(mark, links.ranges, links.documents[0], docs)
        return found.document_id, found.pdf_page

    rule_changed = record is not None and record.rule != EXTRACT_RULE
    marks, ranges = reconcile(links.marks, links.ranges, _sentences(cues), place, rule_changed=rule_changed)
    await store.save(db, item.id, marks, ranges)
    if record is None:
        db.add(RecordingParse(recording_id=item.id, srt_sha256=digest, rule=EXTRACT_RULE))
    else:
        record.srt_sha256, record.rule = digest, EXTRACT_RULE
    await db.flush()


async def ensure_parsed(db: AsyncSession, recording_id: int) -> None:
    """唯一入口:讀取或修改頁次之前呼叫。呼叫端持有 `links_lock`。"""
    await _parse(db, await _recording(db, recording_id))
    await db.commit()


# --- 讀取 ---


async def _linked_document(db: AsyncSession, recording_id: int, document_id: int) -> LinkedDocument:
    item = await _pdf_item(db, document_id)
    found = await db.get(PdfDocument, document_id, populate_existing=True)
    rotations = {row.pdf_page: row.rotation for row in await page_store.pages(db, document_id)}
    count = 0 if found is None else found.page_count
    others = [i for i in await store.linked_recordings(db, document_id) if i != recording_id]
    sha = item.files[0].sha256
    return LinkedDocument(
        document_id=document_id,
        title=item.title,
        page_count=count,
        offset=None if found is None else found.page_offset,
        offset_manual=found is not None and found.page_offset_manual,
        offset_check=found is not None and found.page_offset_check,
        recognizing=document_id in active.snapshot(),
        other_recordings=len(others),
        image_versions=[recognition.image_version(sha, rotations.get(n, 0)) for n in range(1, count + 1)],
    )


async def _response(db: AsyncSession, recording_id: int) -> PageLinksRead:
    links = await store.load(db, recording_id)
    docs = await store.document_pages(db, links.documents)
    marks = []
    for mark in sorted((m for m in links.marks if m.state == STATE_ACTIVE), key=order_key):
        found = resolve(mark, links.ranges, links.documents[0], docs)
        marks.append(
            PageMarkRead.model_validate(
                {
                    "id": mark.id,
                    "origin": mark.origin,
                    "start_ms": mark.start_ms,
                    "cue_index": mark.cue_index,
                    "cue_text": mark.cue_text,
                    "document_id": found.document_id,
                    "document_chosen": mark.document_id is not None,
                    "pdf_page": found.pdf_page,
                    "printed_page": found.printed_page,
                    "page_chosen": mark.pdf_page is not None,
                    "out_of_range": found.out_of_range,
                    "check_reason": mark.check_reason,
                }
            )
        )
    return PageLinksRead(
        documents=[await _linked_document(db, recording_id, i) for i in links.documents],
        ranges=[
            PageRange.model_validate(
                {"id": r.id, "document_id": r.document_id, "from_ms": r.from_ms, "check_reason": r.check_reason}
            )
            for r in links.ranges
        ],
        marks=marks,
    )


async def read(db: AsyncSession, recording_id: int) -> PageLinksRead:
    async with store.links_lock():
        await ensure_parsed(db, recording_id)
        return await _response(db, recording_id)


async def linked_count(db: AsyncSession, document_id: int) -> int:
    if await db.get(Item, document_id) is None:
        raise NotFoundError("找不到這個項目")
    return len(await store.linked_recordings(db, document_id))


# --- 連結 ---


async def _check_new(db: AsyncSession, recording_id: int, document_ids: Sequence[int]) -> Item:
    recording = await _recording(db, recording_id)
    if await _cues(db, recording) is None:
        raise ConflictError(REASON_NO_CUES)
    linked = set(await store.document_ids(db, recording_id))
    for document_id in document_ids:
        item = await db.get(Item, document_id, populate_existing=True)
        if item is None:
            raise NotFoundError("找不到這個項目")
        if item.doc_type != "pdf":
            raise ConflictError(REASON_NOT_PDF)
        if document_id in linked:
            raise ConflictError(REASON_ALREADY_LINKED)
        linked.add(document_id)  # 同一個請求裡重複也算
    return recording


async def _adopt_detached(db: AsyncSession, recording_id: int, document_id: int) -> None:
    """先前被解除的句子由新加入的第一份接手,以自動的頁次重新開始。"""
    links = await store.load(db, recording_id)
    for mark in links.marks:
        if mark.state == STATE_DETACHED:
            mark.state, mark.document_id = STATE_ACTIVE, document_id
            if mark.cue_index is None:  # 解除期間句子消失了
                mark.check_reason = CHECK_CUE_MISSING
    await store.save(db, recording_id, links.marks, links.ranges)


async def add_documents(db: AsyncSession, recording_id: int, document_ids: Sequence[int]) -> PageLinksRead:
    await _check_new(db, recording_id, document_ids)
    drafts = [await recognition.draft_plan(db, i) for i in document_ids]  # 很慢,不持鎖
    async with kb_lock(), page_store.pages_lock(), store.links_lock():
        recording = await _check_new(db, recording_id, document_ids)
        planned = [d.item_id for d in drafts if d is not None and await recognition.save_plan(db, d)]
        existing = await store.document_ids(db, recording_id)
        for order, document_id in enumerate([*existing, *document_ids]):
            if document_id in existing:
                row = await db.get(RecordingDoc, (recording_id, document_id))
                assert row is not None
                row.sort_order = order
            else:
                db.add(RecordingDoc(recording_id=recording_id, document_id=document_id, sort_order=order))
        await db.flush()
        await _parse(db, recording)
        await _adopt_detached(db, recording_id, document_ids[0])
        await db.commit()
    await recognition.start_pending(db, planned)  # 排進辨識後才組回應:`recognizing` 才是真的
    return await read(db, recording_id)


@asynccontextmanager
async def _editing(db: AsyncSession, recording_id: int) -> AsyncIterator[store.Links]:
    """修改一筆錄音的頁次:鎖住、先重新對照、交出目前的列;區塊正常結束才寫回。"""
    async with kb_lock(), store.links_lock():
        await ensure_parsed(db, recording_id)
        links = await store.load(db, recording_id)
        yield links
        await store.save(db, recording_id, links.marks, links.ranges)
        await db.commit()


def _require_linked(links: store.Links, document_id: int) -> None:
    if document_id not in links.documents:
        raise NotFoundError(REASON_NOT_LINKED)


async def reorder(db: AsyncSession, recording_id: int, document_ids: Sequence[int]) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        if sorted(document_ids) != sorted(links.documents):
            raise ConflictError(REASON_ORDER)
        for order, document_id in enumerate(document_ids):
            row = await db.get(RecordingDoc, (recording_id, document_id))
            assert row is not None
            row.sort_order = order
    return await read(db, recording_id)


async def remove_document(db: AsyncSession, recording_id: int, document_id: int) -> PageLinksRead:
    async with kb_lock(), store.links_lock():
        await ensure_parsed(db, recording_id)
        if document_id not in await store.document_ids(db, recording_id):
            raise NotFoundError(REASON_NOT_LINKED)
        await store.remove_link(db, recording_id, document_id)
        await db.commit()
        return await _response(db, recording_id)


# --- 頁次 ---


async def _cue_at(db: AsyncSession, recording_id: int, cue_index: int, start_ms: int) -> tuple[str, int]:
    """(這一句的文字, 相同文字在整份出現幾次)。"""
    cues = await _cues(db, await _recording(db, recording_id)) or []
    if not 0 <= cue_index < len(cues) or cues[cue_index].start_ms != start_ms:
        raise ConflictError(REASON_STALE_CUE)
    text = cues[cue_index].text
    return text, repeats(text, [cue.text for cue in cues])


async def _require_page(db: AsyncSession, document_id: int, pdf_page: int) -> None:
    count = (await store.document_pages(db, [document_id]))[document_id].page_count
    if not 1 <= pdf_page <= count:
        raise OutOfRangeError(f"這份 PDF 共 {count} 頁")


def _find_mark(links: store.Links, mark_id: int) -> Mark:
    for mark in links.marks:
        if mark.id == mark_id and mark.state == STATE_ACTIVE:
            return mark
    raise NotFoundError(REASON_NO_MARK)


async def add_mark(
    db: AsyncSession, recording_id: int, cue_index: int, start_ms: int, document_id: int, pdf_page: int
) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        text, count = await _cue_at(db, recording_id, cue_index, start_ms)
        _require_linked(links, document_id)
        await _require_page(db, document_id, pdf_page)
        mark = Mark(None, ORIGIN_MANUAL, STATE_ACTIVE, start_ms, text, cue_index, 0, None, document_id, pdf_page)
        mark.cue_repeats = count
        links.marks.append(mark)
    return await read(db, recording_id)


async def _choose_document(db: AsyncSession, links: store.Links, mark: Mark, document_id: int) -> None:
    """改選 PDF:指定過頁的保持顯示的印刷頁碼,以新的一份的位移重算。"""
    _require_linked(links, document_id)
    old = links.document_of(mark)
    if document_id == old:
        return
    if mark.pdf_page is not None:
        docs = await store.document_pages(db, [old, document_id])
        mark.pdf_page += (docs[document_id].offset or 0) - (docs[old].offset or 0)
    mark.document_id = document_id


async def _choose_page(db: AsyncSession, links: store.Links, mark: Mark, pdf_page: int) -> None:
    """使用者看著那張圖選的:記 PDF 頁。和自動的值相同就回到自動。"""
    document_id = links.document_of(mark)
    await _require_page(db, document_id, pdf_page)
    offset = (await store.document_pages(db, [document_id]))[document_id].offset
    if mark.origin == ORIGIN_AUTO and pdf_page == auto_pdf_page(mark, document_id, offset):
        mark.pdf_page = None
    else:
        mark.pdf_page, mark.document_id = pdf_page, document_id


def _drop_redundant_document(links: store.Links, mark: Mark) -> None:
    default = default_document(mark.start_ms, links.ranges, links.documents[0])
    if mark.origin == ORIGIN_AUTO and mark.pdf_page is None and mark.document_id == default:
        mark.document_id = None


async def _shown(db: AsyncSession, links: store.Links, mark: Mark) -> tuple[int, int]:
    """這筆現在指到(哪一份, PDF 第幾頁)。"""
    docs = await store.document_pages(db, links.documents)
    found = resolve(mark, links.ranges, links.documents[0], docs)
    return found.document_id, found.pdf_page


async def patch_mark(
    db: AsyncSession,
    recording_id: int,
    mark_id: int,
    pdf_page: int | None,
    document_id: int | None,
    confirmed: bool,
) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        mark = _find_mark(links, mark_id)
        before = await _shown(db, links, mark)
        if document_id is not None:
            await _choose_document(db, links, mark, document_id)
        if pdf_page is not None:
            await _choose_page(db, links, mark, pdf_page)
        _drop_redundant_document(links, mark)
        if confirmed or before != await _shown(db, links, mark):  # 改過就是看過了
            mark.check_reason = None
    return await read(db, recording_id)


async def delete_mark(db: AsyncSession, recording_id: int, mark_id: int) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        mark = _find_mark(links, mark_id)
        mark.state = STATE_DELETED
        if mark.check_reason != CHECK_CORRECTED:
            mark.check_reason = None
    return await read(db, recording_id)


# --- 分界 ---


async def add_range(
    db: AsyncSession, recording_id: int, cue_index: int, start_ms: int, document_id: int
) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        text, count = await _cue_at(db, recording_id, cue_index, start_ms)
        _require_linked(links, document_id)
        links.ranges = [r for r in links.ranges if r.from_ms != start_ms]
        links.ranges.append(Range(None, document_id, start_ms, text, cue_repeats=count, cue_index=cue_index))
        until = min((r.from_ms for r in links.ranges if r.from_ms > start_ms), default=None)
        for mark in links.marks:
            if mark.pdf_page is None and start_ms <= mark.start_ms and (until is None or mark.start_ms < until):
                mark.document_id = None
    return await read(db, recording_id)


def _find_range(links: store.Links, range_id: int) -> Range:
    for item in links.ranges:
        if item.id == range_id:
            return item
    raise NotFoundError(REASON_NO_RANGE)


async def patch_range(db: AsyncSession, recording_id: int, range_id: int, confirmed: bool) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        item = _find_range(links, range_id)
        if confirmed:
            item.check_reason = None
    return await read(db, recording_id)


async def delete_range(db: AsyncSession, recording_id: int, range_id: int) -> PageLinksRead:
    async with _editing(db, recording_id) as links:
        item = _find_range(links, range_id)
        links.ranges = [r for r in links.ranges if r is not item]
    return await read(db, recording_id)


# --- 位移(D3、D7)---


async def _forget_moved_of(db: AsyncSession, document_id: int) -> None:
    for recording_id in await store.linked_recordings(db, document_id):
        links = await store.load(db, recording_id)
        for mark in links.marks:
            if mark.moved_document_id == document_id:
                store.forget_moved(mark)
        await store.save(db, recording_id, links.marks, links.ranges)


async def set_offset(db: AsyncSession, document_id: int, offset: int | None) -> None:
    """`None` = 回到自動並立即重算。值變了,這份的自動頁次一律改由位移換算。"""
    await _pdf_item(db, document_id)
    if offset is not None and not -MAX_OFFSET <= offset <= MAX_OFFSET:
        raise OutOfRangeError(f"位移要在 -{MAX_OFFSET} 到 {MAX_OFFSET} 之間")
    draft = await recognition.draft_plan(db, document_id)  # 很慢,不持鎖
    async with kb_lock(), page_store.pages_lock(), store.links_lock():
        await _pdf_item(db, document_id)
        planned = draft is not None and await recognition.save_plan(db, draft)
        found = await page_store.document(db, document_id)
        assert found is not None
        before = found.page_offset
        found.page_offset_manual = offset is not None
        found.page_offset_check = False
        if offset is not None:
            found.page_offset = offset
        await db.flush()
        if offset is None:
            await page_store.refresh_offset(db, document_id)
        if found.page_offset != before:
            await _forget_moved_of(db, document_id)
        await db.commit()
    if planned:
        await recognition.start_pending(db, [document_id])
