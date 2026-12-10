"""項目 → 段落(design D3):讀知識庫的 TXT/SRT、算來源指紋、重切段寫資料庫。

切段器依 `items.kind` 選:錄音走 `segmenter.py`、文件走 `doc_segmenter.py`(從知識庫原檔重新抽取文字)。
切段器的輸出型別 `SegmentDraft` 已含全部位置欄位。重切段＝刪掉該項目全部段落再插入新的(段落 id 會變,
舊向量隨之成為孤兒列,補算時丟掉)。
"""

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Literal, cast
from weakref import WeakKeyDictionary

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item, ItemIndex, Segment
from app.services.documents.extract import extract_document
from app.services.documents.model import DocType, ExtractError
from app.services.index import doc_segmenter
from app.services.index.embed_text import text_sha256
from app.services.index.segmenter import (
    OVERLAP_SENTENCES,
    SEGMENTER,
    TARGET_CHARS,
    SegmentDraft,
    segment,
    sentences_from_transcript,
)
from app.services.library import layout, transcripts
from app.services.library.roles import ROLE_POLISHED_SRT, ROLE_POLISHED_TXT

ERROR_SOURCE_MISSING = "source_missing"
ERROR_SOURCE_UNREADABLE = "source_unreadable"

_generation = 0
_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def _segments_lock() -> asyncio.Lock:
    """切段串行化:索引工作、預估與測試可能同時對同一個項目重切段(每個事件迴圈各一把,理由同 kb_lock)。"""
    loop = asyncio.get_running_loop()
    lock = _locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _locks[loop] = lock
    return lock


def segments_generation() -> int:
    """行程內的段落表變更次數(重切段才會變),記憶體快取以它當版本。"""
    return _generation


class SourceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def segmenter_of(item: Item) -> str:
    """這個項目目前該用的切段器名稱(含版本);文件依格式。呼叫時才讀常數,改版後既有項目即過期。"""
    if item.kind == "document" and item.doc_type is not None:
        return doc_segmenter.segmenter_name(cast(DocType, item.doc_type))
    return SEGMENTER


def source_fingerprint(item: Item) -> str:
    """錄音:`sha256("{txt_sha}|{srt_sha 或空字串}|{timed}")`,取自 item_files.sha256 與 items.timed。

    文件:`sha256("doc|{原檔 sha256}")`(切段器版本不在指紋裡,它由 `item_index.segmenter` 單獨比對)。
    """
    if item.kind == "document":
        raw = f"doc|{item.files[0].sha256 if item.files else ''}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
    shas = {f.role: f.sha256 for f in item.files}
    raw = f"{shas.get(ROLE_POLISHED_TXT, '')}|{shas.get(ROLE_POLISHED_SRT, '')}|{bool(item.timed)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _read(path_name: str, path: Path) -> bytes:
    try:
        return await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError as exc:
        raise SourceError(ERROR_SOURCE_MISSING, f"找不到檔案:{path_name}") from exc
    except OSError as exc:
        raise SourceError(ERROR_SOURCE_UNREADABLE, f"無法讀取檔案 {path_name}:{exc.strerror or exc}") from exc


async def _draft_document(item: Item, category_name: str) -> list[SegmentDraft]:
    doc_type = item.doc_type
    if doc_type is None or not item.files:
        return []
    path = layout.item_file_path(category_name, item.title, item.files[0].role)
    raw = await _read(path.name, path)
    try:
        extracted = await asyncio.to_thread(extract_document, raw, cast(DocType, doc_type))
    except ExtractError as exc:
        raise SourceError(ERROR_SOURCE_UNREADABLE, f"{path.name}:{exc.reason}") from exc
    return doc_segmenter.segment_document(extracted, doc_segmenter.DOC_TARGET_CHARS)


async def draft_segments(item: Item, category_name: str) -> list[SegmentDraft]:
    """錄音:讀 TXT(與 timed 項目的 SRT)切成段落草稿;文件:讀原檔抽取後切段。讀不到丟 SourceError(訊息含檔名)。"""
    if item.kind == "document":
        return await _draft_document(item, category_name)
    if item.kind != "recording":
        return []
    txt_path = layout.item_file_path(category_name, item.title, ROLE_POLISHED_TXT)
    raw = await _read(txt_path.name, txt_path)
    try:
        text = transcripts.decode_text(raw)
    except transcripts.TranscriptError as exc:
        raise SourceError(ERROR_SOURCE_UNREADABLE, f"{txt_path.name}:{exc}") from exc
    cues: list[tuple[int, int]] | None = None
    if item.timed and any(f.role == ROLE_POLISHED_SRT for f in item.files):
        srt_path = layout.item_file_path(category_name, item.title, ROLE_POLISHED_SRT)
        try:
            parsed = transcripts.parse_srt(transcripts.decode_text(await _read(srt_path.name, srt_path)))
            cues = [(c.start_ms, c.end_ms) for c in parsed]
        except (SourceError, transcripts.TranscriptError):
            cues = None  # 字幕壞了就當沒有時間對應,不讓索引失敗
    sentences = sentences_from_transcript(text, cues, bool(item.timed))
    return segment(sentences, TARGET_CHARS, OVERLAP_SENTENCES)


def needs_resegment(item: Item, index_row: ItemIndex | None) -> bool:
    return (
        index_row is None
        or index_row.segmenter != segmenter_of(item)
        or index_row.source_sha256 != source_fingerprint(item)
    )


Outcome = Literal["unchanged", "changed", "failed", "missing_item"]


async def ensure_segments(db: AsyncSession, item_id: int, *, verify_source: bool = False) -> Outcome:
    async with _segments_lock():
        return await _ensure_segments(db, item_id, verify_source)


async def _ensure_segments(db: AsyncSession, item_id: int, verify_source: bool) -> Outcome:
    """需要時重切段並寫資料庫(提交)。讀不到來源 → 該項目 error_code 記下原因、回 'failed'。

    `verify_source`:切段版本與來源指紋都沒變時仍讀一次來源(不花錢),偵測使用者在檔案總管刪掉或弄壞了它;
    讀得到就清掉先前的 source_* 錯誤。段落不會因此被替換(替換會讓段落 id 改變、向量白算)。
    """
    global _generation
    item = await db.get(Item, item_id)
    if item is None:
        return "missing_item"
    index_row = await db.get(ItemIndex, item_id)
    if not needs_resegment(item, index_row) and not verify_source:
        return "unchanged"
    category = await db.get(Category, item.category_id)
    category_name = category.name if category is not None else ""
    try:
        drafts = await draft_segments(item, category_name)
    except SourceError as exc:
        if index_row is None:
            index_row = ItemIndex(item_id=item_id, segmenter="", source_sha256="")
            db.add(index_row)
        index_row.error_code = exc.code
        index_row.error_message = str(exc)
        await db.commit()
        return "failed"
    if not needs_resegment(item, index_row):
        if index_row is not None and index_row.error_code in (ERROR_SOURCE_MISSING, ERROR_SOURCE_UNREADABLE):
            index_row.error_code = None
            index_row.error_message = None
            await db.commit()
        return "unchanged"
    await db.execute(delete(Segment).where(Segment.item_id == item_id))
    for draft in drafts:
        db.add(
            Segment(
                item_id=item_id,
                seq=draft.seq,
                text=draft.text,
                text_sha256=text_sha256(draft.text),
                start_ms=draft.start_ms,
                end_ms=draft.end_ms,
                sentence_from=draft.sentence_from,
                sentence_to=draft.sentence_to,
                page=draft.page,
                heading_path=None
                if draft.heading_path is None
                else json.dumps(draft.heading_path, ensure_ascii=False),
                line_from=draft.line_from,
                line_to=draft.line_to,
            )
        )
    if index_row is None:
        index_row = ItemIndex(item_id=item_id, segmenter=segmenter_of(item), source_sha256="")
        db.add(index_row)
    index_row.segmenter = segmenter_of(item)
    index_row.source_sha256 = source_fingerprint(item)
    index_row.error_code = None
    index_row.error_message = None
    await db.commit()
    _generation += 1
    return "changed"
