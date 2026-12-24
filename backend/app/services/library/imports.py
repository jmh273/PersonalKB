"""匯入、來源比對與覆寫更新(design D6、D7、D8)。

這裡協調資料庫與檔案,但自己不寫檔:所有寫入走 kb_files。來源資料夾永遠只讀。
"""

import asyncio
import os
import uuid
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item, ItemFile
from app.schemas.library import ImportResult, ScanResponse, SourceGroup
from app.services.documents import doc_imports
from app.services.library import kb_files, layout, source_scan
from app.services.library.errors import ConflictError, InvalidInputError, NotFoundError
from app.services.library.kb_location import kb_root
from app.services.library.locks import kb_lock
from app.services.library.names import name_key, unique_title
from app.services.library.roles import PKB_BAK_SUFFIX, ROLES
from app.services.library.source_scan import GroupInfo, SourceError

MAX_TITLE_LENGTH = 200


def _reason_of(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


async def _scan_groups(folder: Path, root: Path) -> list[GroupInfo]:
    try:
        return await asyncio.to_thread(source_scan.scan_folder, folder, root)
    except SourceError as exc:
        raise InvalidInputError(str(exc)) from exc


async def _load_scan(source_dir: str) -> tuple[Path, list[GroupInfo]]:
    """匯入與更新用:來源是先前讀取過的資料夾。"""
    root = kb_root()
    folder = Path(source_dir)
    if not folder.is_dir():
        raise InvalidInputError(f"找不到來源資料夾:{source_dir}")
    return folder, await _scan_groups(folder, root)


async def _load_selection(paths: list[str]) -> tuple[Path, list[str], list[GroupInfo]]:
    """讀取用:使用者指定的資料夾或檔案。"""
    root = kb_root()
    try:
        selected = source_scan.normalize_inputs(paths)
    except SourceError as exc:
        raise InvalidInputError(str(exc)) from exc
    return selected.folder, selected.filenames, await _scan_groups(selected.folder, root)


async def _item_by_source_key(db: AsyncSession, key: str) -> Item | None:
    return (await db.execute(select(Item).where(Item.source_key == key))).scalar_one_or_none()


def _stored(item: Item) -> dict[str, tuple[int, str]]:
    return {f.role: (f.size_bytes, f.sha256) for f in item.files}


async def scan(db: AsyncSession, paths: list[str]) -> ScanResponse:
    """讀取來源資料夾:列出各組與狀態,並把已匯入各組的比對結果寫回 items.source_changed。"""
    folder, filenames, groups = await _load_selection(paths)
    result: list[SourceGroup] = []
    for group in groups:
        item = await _item_by_source_key(db, source_scan.source_key(folder, group.prefix))
        if group.reason is not None:
            result.append(
                SourceGroup(
                    prefix=group.prefix,
                    status="unavailable",
                    reason=group.reason,
                    item_id=item.id if item else None,
                    has_srt=group.has_srt,
                    has_polished_txt=group.has_polished_txt,
                )
            )
            continue
        status: Literal["new", "imported", "source_updated"]
        if item is None:
            status = "new"
        else:
            same = await asyncio.to_thread(source_scan.compare_files, _stored(item), group.files)
            item.source_changed = not same
            status = "imported" if same else "source_updated"
        result.append(
            SourceGroup(
                prefix=group.prefix,
                status=status,
                reason=None,
                item_id=item.id if item else None,
                has_srt=group.has_srt,
                    has_polished_txt=group.has_polished_txt,
            )
        )
    await db.commit()
    return ScanResponse(
        source_dir=str(folder),
        preselect=source_scan.find_preselect(groups, filenames),
        groups=result,
    )


def _copy_group(group: GroupInfo, targets: dict[str, Path]) -> dict[str, kb_files.CopyResult]:
    """把一組的各角色複製成暫存檔;中途失敗 → 清掉這一組已寫的暫存檔再丟出。"""
    temps = {role: layout.temp_path(path) for role, path in targets.items()}
    copied: dict[str, kb_files.CopyResult] = {}
    try:
        for role, path in temps.items():
            copied[role] = kb_files.copy_to_temp(group.files[role], path)
    except BaseException:
        kb_files.discard_temps(list(temps.values()))
        raise
    return copied


def _apply_fields(item: Item, group: GroupInfo, folder: Path) -> None:
    item.recorded_at = group.recorded_at
    item.recorded_at_source = group.recorded_at_source
    item.duration_s = group.duration_s
    item.timed = group.timed
    item.source_dir = str(Path(os.path.realpath(folder)))
    item.source_prefix = group.prefix
    item.source_key = source_scan.source_key(folder, group.prefix)
    item.source_changed = False


def _sync_files(item: Item, copied: dict[str, kb_files.CopyResult]) -> None:
    """依複製結果更新 item_files:就地更新既有的角色、新增沒有的、刪掉來源已沒有的(避免同一次 flush 內撞 UNIQUE)。"""
    existing = {file.role: file for file in item.files}
    for role, file in existing.items():
        if role not in copied:
            item.files.remove(file)
    for role, result in copied.items():
        if role in existing:
            existing[role].size_bytes = result.size
            existing[role].sha256 = result.sha256
        else:
            item.files.append(ItemFile(role=role, size_bytes=result.size, sha256=result.sha256))


async def _taken_title_keys(db: AsyncSession, category_id: int, category_name: str) -> set[str]:
    rows = await db.execute(select(Item.title_key).where(Item.category_id == category_id))
    keys = {str(key) for key in rows.scalars()}
    keys |= await asyncio.to_thread(layout.titles_in_folder, layout.category_dir(category_name))
    return keys


async def _import_one(
    db: AsyncSession, folder: Path, group: GroupInfo, category_id: int, category_name: str
) -> Item:
    if group.reason is not None:
        raise ConflictError(group.reason)
    if await _item_by_source_key(db, source_scan.source_key(folder, group.prefix)) is not None:
        raise ConflictError("這一組已經匯入過(來源有更新時,請在資料頁的項目上按更新)")
    title = unique_title(group.prefix, await _taken_title_keys(db, category_id, category_name))
    if len(title) > MAX_TITLE_LENGTH:
        raise ConflictError(f"標題超過 {MAX_TITLE_LENGTH} 個字,無法匯入")
    roles = [role for role in ROLES if role in group.files]
    finals = {role: layout.item_file_path(category_name, title, role) for role in roles}
    temps = [layout.temp_path(path) for path in finals.values()]
    copied = await asyncio.to_thread(_copy_group, group, finals)

    op_id = uuid.uuid4().hex
    await asyncio.to_thread(
        kb_files.apply_renames, op_id, [(layout.temp_path(p), p) for p in finals.values()], temps
    )
    item = Item(kind="recording", category_id=category_id, title=title, title_key=name_key(title))
    _apply_fields(item, group, folder)
    _sync_files(item, copied)
    db.add(item)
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


async def import_groups(
    db: AsyncSession, source_dir: str, prefixes: list[str], category_id: int
) -> list[ImportResult]:
    """每組獨立完成或獨立失敗;結果逐組列出。分類不存在 → NotFoundError(整個請求)。"""
    category = await db.get(Category, category_id)
    if category is None:
        raise NotFoundError("找不到這個分類")
    folder, groups = await _load_scan(source_dir)
    by_prefix = {group.prefix.casefold(): group for group in groups}
    # rollback 會讓 ORM 物件過期;先取出純值,各組之間才不會碰到延遲載入。
    category_name = category.name
    results: list[ImportResult] = []
    async with kb_lock():
        for prefix in prefixes:
            group = by_prefix.get(prefix.casefold())
            try:
                if group is None:
                    raise ConflictError(f"來源資料夾裡找不到「{prefix}」這一組")
                item = await _import_one(db, folder, group, category_id, category_name)
            except Exception as exc:  # noqa: BLE001 - 每組獨立:一組失敗不影響其他組
                await db.rollback()
                results.append(ImportResult(prefix=prefix, item_id=None, title=None, error=_reason_of(exc)))
                continue
            results.append(ImportResult(prefix=prefix, item_id=item.id, title=item.title, error=None))
    return results


async def update_from_source(
    db: AsyncSession, item_id: int, confirmed: list[int] | None = None
) -> Item:
    """以來源目前的檔案覆寫知識庫內這組檔案;失敗 → 回到更新前(檔案與紀錄)。"""
    existing_item = await db.get(Item, item_id)
    if existing_item is not None and existing_item.kind == "document":
        # 文件有自己的更新流程(拿同一把鎖)
        return await doc_imports.update_document(db, item_id, confirmed)
    async with kb_lock():
        item = await db.get(Item, item_id)
        if item is None or item.kind != "recording":
            raise NotFoundError("找不到這個項目")
        if not item.source_dir or not item.source_prefix:
            raise ConflictError("這個項目沒有來源紀錄,無法更新")
        category = await db.get(Category, item.category_id)
        if category is None:
            raise NotFoundError("找不到這個項目的分類")
        folder, groups = await _load_scan(item.source_dir)
        group = next((g for g in groups if g.prefix.casefold() == item.source_prefix.casefold()), None)
        if group is None:
            raise ConflictError(f"來源資料夾裡已找不到「{item.source_prefix}」這一組")
        if group.reason is not None:
            raise ConflictError(f"來源這一組目前不可匯入:{group.reason}")

        new_roles = [role for role in ROLES if role in group.files]
        finals = {role: layout.item_file_path(category.name, item.title, role) for role in new_roles}
        copied = await asyncio.to_thread(_copy_group, group, finals)
        temps = [layout.temp_path(p) for p in finals.values()]

        old_roles = [file.role for file in item.files]
        backups = [
            (path, path.with_name(path.name + PKB_BAK_SUFFIX))
            for path in (layout.item_file_path(category.name, item.title, role) for role in old_roles)
            if path.exists()
        ]
        pairs = [*backups, *((layout.temp_path(p), p) for p in finals.values())]
        op_id = uuid.uuid4().hex
        await asyncio.to_thread(kb_files.apply_renames, op_id, pairs, temps)

        _apply_fields(item, group, folder)
        _sync_files(item, copied)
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
