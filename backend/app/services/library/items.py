"""項目:清單、移動、刪除、音訊路徑與字幕。檔案寫入走 kb_files(批次改名＋日誌)。"""

import asyncio
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item
from app.schemas.library import Cue, TranscriptRead
from app.services.documents.recognition import store as page_store
from app.services.library import kb_files, layout, transcripts
from app.services.library.cues import read_cues
from app.services.library.errors import ConflictError, NotFoundError
from app.services.library.locks import kb_lock
from app.services.library.names import name_key, unique_title
from app.services.library.roles import (
    ALL_ROLE_SUFFIX,
    PKB_DEL_SUFFIX,
    ROLE_POLISHED_SRT,
    ROLE_POLISHED_TXT,
)
from app.services.page_links import store as page_links


async def list_items(db: AsyncSession, category_id: int | None = None) -> list[Item]:
    query = select(Item)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    # 錄音日期新到舊;沒有日期的排最後;同日期以 id 新到舊。
    query = query.order_by(Item.recorded_at.is_(None), Item.recorded_at.desc(), Item.id.desc())
    return list((await db.execute(query)).scalars())


async def get_item(db: AsyncSession, item_id: int) -> Item:
    item = await db.get(Item, item_id)
    if item is None:
        raise NotFoundError("找不到這個項目")
    return item


async def _category_of(db: AsyncSession, item: Item) -> Category:
    category = await db.get(Category, item.category_id)
    if category is None:
        raise NotFoundError("找不到這個項目的分類")
    return category


def _tracked_paths(item: Item, category_name: str, title: str | None = None) -> dict[str, Path]:
    # 依 item.files 的角色(錄音三個、文件一個)推出路徑,不是只看錄音角色。
    return {
        file.role: layout.item_file_path(category_name, title or item.title, file.role)
        for file in item.files
        if file.role in ALL_ROLE_SUFFIX
    }


async def move_item(db: AsyncSession, item_id: int, category_id: int) -> Item:
    async with kb_lock():
        item = await get_item(db, item_id)
        target = await db.get(Category, category_id)
        if target is None:
            raise NotFoundError("找不到目標分類")
        if target.id == item.category_id:
            return item
        source = await _category_of(db, item)
        old_paths = _tracked_paths(item, source.name)
        for path in old_paths.values():
            if not path.exists():
                raise ConflictError(f"找不到檔案:{path.name}")

        rows = await db.execute(select(Item.title_key).where(Item.category_id == target.id))
        taken = {str(key) for key in rows.scalars()}
        taken |= await asyncio.to_thread(layout.titles_in_folder, layout.category_dir(target.name))
        new_title = unique_title(item.title, taken)
        new_paths = _tracked_paths(item, target.name, new_title)

        await asyncio.to_thread(kb_files.create_category_dir, target.name)
        op_id = uuid.uuid4().hex
        pairs = [(old_paths[role], new_paths[role]) for role in old_paths]
        await asyncio.to_thread(kb_files.apply_renames, op_id, pairs)
        item.category_id = target.id
        item.title = new_title
        item.title_key = name_key(new_title)
        try:
            await db.commit()
        except BaseException:
            await db.rollback()
            await asyncio.to_thread(kb_files.undo, op_id)
            raise
        await asyncio.to_thread(kb_files.mark_committed, op_id)
        await asyncio.to_thread(kb_files.finish, op_id)
        await db.refresh(item)
        return item


async def _unlink_everywhere(db: AsyncSession, document_id: int) -> None:
    """刪除 PDF 前,在每筆連到它的錄音解除(page-links D4):只靠 CASCADE 的話指定過的頁次會直接消失。"""
    for recording_id in await page_links.linked_recordings(db, document_id):
        await page_links.remove_link(db, recording_id, document_id)


async def delete_item(db: AsyncSession, item_id: int) -> None:
    # 取鎖順序固定:kb → pages → links。持 pages_lock:背景補建頁資料不會寫到剛刪掉的項目
    async with kb_lock(), page_store.pages_lock(), page_links.links_lock():
        item = await get_item(db, item_id)
        category = await _category_of(db, item)
        pairs = [
            (path, path.with_name(path.name + PKB_DEL_SUFFIX))
            for path in _tracked_paths(item, category.name).values()
            if path.exists()
        ]
        op_id = uuid.uuid4().hex
        await asyncio.to_thread(kb_files.apply_renames, op_id, pairs)
        try:
            await _unlink_everywhere(db, item.id)
            await db.delete(item)
            await db.commit()
        except BaseException:
            await db.rollback()
            await asyncio.to_thread(kb_files.undo, op_id)
            raise
        await asyncio.to_thread(kb_files.mark_committed, op_id)
        await asyncio.to_thread(kb_files.finish, op_id)


async def role_path(db: AsyncSession, item_id: int, role: str) -> Path:
    """項目某角色檔在知識庫內的路徑;項目不存在、沒有這個角色、或檔案不在 → NotFoundError(說明檔名)。"""
    item = await get_item(db, item_id)
    if item.kind != "recording" or role not in {file.role for file in item.files}:
        raise NotFoundError("這個項目沒有這個檔案")
    category = await _category_of(db, item)
    path = layout.item_file_path(category.name, item.title, role)
    if not path.is_file():
        raise NotFoundError(f"找不到檔案:{path.name}")
    return path


async def read_transcript(db: AsyncSession, item_id: int) -> TranscriptRead:
    """SRT 可解析且各區塊開始時間不遞減 → 逐句時間;否則只有 TXT 的各行文字。逐句資料以 SRT 本身為準。"""
    item = await get_item(db, item_id)
    txt_path = await role_path(db, item_id, ROLE_POLISHED_TXT)
    try:
        lines = transcripts.parse_txt(transcripts.decode_text(await asyncio.to_thread(txt_path.read_bytes)))
    except transcripts.TranscriptError as exc:
        raise ConflictError(f"{txt_path.name}:{exc}") from exc
    cues: list[Cue] | None = None
    if ROLE_POLISHED_SRT in {file.role for file in item.files}:
        parsed = await read_cues(await role_path(db, item_id, ROLE_POLISHED_SRT))
        if parsed is not None:
            cues = [Cue(start_ms=c.start_ms, end_ms=c.end_ms, text=c.text) for c in parsed]
    return TranscriptRead(cues=cues, lines=lines)

