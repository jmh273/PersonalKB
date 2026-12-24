"""文件的匯入、來源比對與覆寫更新(design D3、D6)。

這裡協調資料庫與檔案,但自己不寫檔:所有寫入走 kb_files。來源資料夾永遠只讀。
抽取在複製之前做、用讀進記憶體的同一份位元組;複製後比對雜湊,不同 → 來源在兩次讀之間被改,該檔失敗並回滾。
"""

import asyncio
import hashlib
import os
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item, ItemFile
from app.schemas.documents import (
    DocImportResult,
    DocScanResponse,
    DocSourceFile,
    RecognitionNeed,
)
from app.services.documents import doc_names, doc_scan
from app.services.documents.doc_scan import DocFile, ExistingDoc
from app.services.documents.extract import extract_document
from app.services.documents.model import DocType, ExtractError
from app.services.documents.recognition import plan, relocate, store
from app.services.library import kb_files, layout
from app.services.library.errors import ConflictError, InvalidInputError, NotFoundError
from app.services.library.kb_location import kb_root
from app.services.library.locks import kb_lock
from app.services.library.names import name_key
from app.services.library.roles import PKB_BAK_SUFFIX, doc_role_of
from app.services.library.source_scan import SourceError
from app.services.ocr import service as ocr
from app.services.page_links import store as page_links

REASON_VANISHED = "讀取時來源檔正在變動,請再試一次"
REASON_PATH_TOO_LONG = "知識庫內的路徑會超過 Windows 260 字元上限,請把檔名改短後再匯入"
REASON_CHANGED = "知識庫內的檔案在比對期間變動了,請再試一次"
REASON_LOST_PAGES = "會清除的頁和剛才確認的不同,請重新確認"
MATCH_ATTEMPTS = 3


def _reason_of(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


async def _existing_documents(db: AsyncSession) -> list[ExistingDoc]:
    rows = await db.execute(
        select(Item, Category.name).join(Category, Category.id == Item.category_id).where(Item.kind == "document")
    )
    existing: list[ExistingDoc] = []
    for item, category_name in rows.all():
        if not item.files:
            continue
        stored = item.files[0]
        existing.append(
            ExistingDoc(item.source_key, stored.size_bytes, stored.sha256, category_name, item.title, item.id)
        )
    return existing


async def _scan_folder(db: AsyncSession, paths: list[str]) -> doc_scan.DocScan:
    existing = await _existing_documents(db)
    try:
        return await asyncio.to_thread(doc_scan.scan_documents, paths, kb_root(), existing)
    except SourceError as exc:
        raise InvalidInputError(str(exc)) from exc


async def scan(db: AsyncSession, paths: list[str]) -> DocScanResponse:
    """讀取來源:列出支援的檔與狀態,並把已匯入各檔的比對結果寫回 items.source_changed。"""
    result = await _scan_folder(db, paths)
    for file in result.files:
        if file.item_id is not None and file.status in ("imported", "source_updated"):
            item = await db.get(Item, file.item_id)
            if item is not None:
                item.source_changed = file.status == "source_updated"
    await db.commit()
    return DocScanResponse(
        source_dir=str(result.folder),
        preselect=result.preselect,
        files=[
            DocSourceFile(
                name=f.name, doc_type=f.doc_type, status=f.status, reason=f.reason, item_id=f.item_id
            )
            for f in result.files
        ],
    )


def _needs_recognition(planned: plan.Plan) -> RecognitionNeed | None:
    """元件不可用而有待辨識的頁:哪幾頁、元件是什麼狀態;句子由前端組(import-source-picker D7)。"""
    pending = [p.pdf_page for p in planned.pages if p.status == "pending"]
    found = ocr.availability()
    if not pending or found.available or found.code == "maintenance":
        return None
    return RecognitionNeed.model_validate(
        {
            "pages": pending,
            "whole": len(pending) == len(planned.pages),
            "component": found.code,
            "action": found.action,
        }
    )


def _warning(notes: list[str], original_name: str, adjusted: bool) -> str | None:
    parts = list(notes)
    if adjusted:
        parts.append(f"檔名已調整,原檔名為「{original_name}」")
    return ";".join(parts) or None


async def _taken_keys(db: AsyncSession, category_id: int, folder: Path) -> tuple[set[str], list[str]]:
    rows = await db.execute(select(Item.title_key).where(Item.category_id == category_id))
    keys = {str(key) for key in rows.scalars()}
    keys |= await asyncio.to_thread(layout.titles_in_folder, folder)
    names = await asyncio.to_thread(lambda: sorted(os.listdir(folder)) if folder.is_dir() else [])
    return keys, names


async def _stage_copy(source: Path, temp: Path, data: bytes) -> kb_files.CopyResult:
    """複製到暫存檔並比對雜湊:與抽取時讀到的位元組不同(兩次讀之間來源被改)→ 清掉暫存檔、ConflictError。"""
    try:
        copied = await asyncio.to_thread(kb_files.copy_to_temp, source, temp)
    except BaseException:
        await asyncio.to_thread(kb_files.discard_temps, [temp])
        raise
    if copied.sha256 != hashlib.sha256(data).hexdigest():
        await asyncio.to_thread(kb_files.discard_temps, [temp])
        raise ConflictError(REASON_VANISHED)
    return copied


async def _read_source_bytes(source: Path) -> bytes:
    """更新用:來源不在或讀不到 → ConflictError。"""
    try:
        return await asyncio.to_thread(source.read_bytes)
    except FileNotFoundError as exc:
        raise ConflictError(f"來源檔不存在:{source}") from exc
    except OSError as exc:
        raise ConflictError(f"無法讀取來源檔 {source}:{exc.strerror or exc}") from exc


async def _extract_notes(data: bytes, doc_type: DocType) -> tuple[list[str], plan.Plan | None]:
    """抽得出內容才能匯入或更新。PDF 做逐頁計畫(掃描與亂碼頁照常收);其他格式抽文字。"""
    try:
        if doc_type == "pdf":
            return [], await plan.plan_pages(data)
        return (await asyncio.to_thread(extract_document, data, doc_type)).warnings, None
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc


def _duplicate_of(known: list[ExistingDoc], data: bytes) -> ExistingDoc | None:
    """與已知文件(資料庫既有的 ＋ 同批已匯入的)內容完全相同者;先比大小、相同才算雜湊。"""
    digest: str | None = None
    for doc in known:
        if doc.size != len(data):
            continue
        digest = digest or hashlib.sha256(data).hexdigest()
        if digest == doc.sha256:
            return doc
    return None


async def _import_one(
    db: AsyncSession, folder: Path, info: DocFile, category: Category, known: list[ExistingDoc]
) -> DocImportResult:
    if info.status in ("imported", "source_updated"):
        raise ConflictError("這個檔案已經匯入過(來源有更新時,請在資料頁的項目上按更新)")
    if info.status == "unavailable":
        raise ConflictError(info.reason or "這個檔案不能匯入")
    try:
        data = await asyncio.to_thread(info.path.read_bytes)
    except OSError as exc:
        raise ConflictError(f"無法讀取檔案:{exc.strerror or exc}") from exc
    notes, planned = await _extract_notes(data, info.doc_type)
    needs_recognition = None if planned is None else _needs_recognition(planned)

    duplicate = _duplicate_of(known, data)
    if duplicate is not None:
        raise ConflictError(f"內容與「{duplicate.category_name}/{duplicate.title}」相同")

    base, ext, adjusted = doc_names.split_doc_name(info.name)
    category_dir = layout.category_dir(category.name)
    taken, folder_names = await _taken_keys(db, category.id, category_dir)
    title = doc_names.pick_doc_title(base, ext, taken, folder_names)
    role = doc_role_of(info.doc_type)
    final = layout.item_file_path(category.name, title, role)
    temp = layout.temp_path(final)
    if len(str(temp)) > doc_names.MAX_PATH_CHARS:
        raise ConflictError(REASON_PATH_TOO_LONG)

    copied = await _stage_copy(info.path, temp, data)

    op_id = uuid.uuid4().hex
    await asyncio.to_thread(kb_files.apply_renames, op_id, [(temp, final)], [temp])
    item = Item(
        kind="document",
        category_id=category.id,
        title=title,
        title_key=name_key(title),
        recorded_at=info.recorded_at,
        recorded_at_source=info.recorded_at_source,
        duration_s=None,
        timed=False,
        source_dir=str(Path(os.path.realpath(folder))),
        source_prefix=info.name,
        source_key=info.source_key,
        source_changed=False,
    )
    item.files.append(ItemFile(role=role, size_bytes=copied.size, sha256=copied.sha256))
    db.add(item)
    try:
        async with store.pages_lock():
            if planned is not None:
                await db.flush()
                await plan.apply_plan(db, item.id, copied.sha256, planned)
            await db.commit()
    except BaseException:
        await db.rollback()
        await asyncio.to_thread(kb_files.undo, op_id)
        raise
    await asyncio.to_thread(kb_files.mark_committed, op_id)
    await asyncio.to_thread(kb_files.finish, op_id)
    await db.refresh(item)
    known.append(ExistingDoc(item.source_key, copied.size, copied.sha256, category.name, item.title, item.id))
    return DocImportResult(
        name=info.name,
        item_id=item.id,
        title=item.title,
        error=None,
        warning=_warning(notes, info.name, adjusted),
        needs_recognition=needs_recognition,
    )


async def import_documents(
    db: AsyncSession, source_dir: str, names: list[str], category_id: int
) -> list[DocImportResult]:
    """每個檔獨立完成或獨立失敗;結果逐檔列出。分類不存在 → NotFoundError(整個請求)。"""
    category = await db.get(Category, category_id)
    if category is None:
        raise NotFoundError("找不到這個分類")
    if not Path(source_dir).is_dir():
        raise InvalidInputError(f"找不到來源資料夾:{source_dir}")
    scanned = await _scan_folder(db, [source_dir])
    by_name = {f.name.casefold(): f for f in scanned.files}
    category_id_value = category.id
    known = await _existing_documents(db)  # 同批先匯入的檔會加進來,後面的檔才擋得到「內容重複」
    results: list[DocImportResult] = []
    async with kb_lock():
        for name in names:
            info = by_name.get(name.casefold())
            try:
                if info is None:
                    raise ConflictError(f"來源資料夾裡找不到「{name}」,或它不是支援的格式")
                # rollback 會讓 ORM 物件過期;每個檔重取分類,各檔之間才不會碰到延遲載入。
                fresh = await db.get(Category, category_id_value)
                if fresh is None:
                    raise NotFoundError("找不到這個分類")
                results.append(await _import_one(db, scanned.folder, info, fresh, known))
            except Exception as exc:  # noqa: BLE001 - 每個檔獨立:一個失敗不影響其他檔
                await db.rollback()
                results.append(
                    DocImportResult(
                        name=name,
                        item_id=None,
                        title=None,
                        error=_reason_of(exc),
                        warning=None,
                        needs_recognition=None,
                    )
                )
    return results


@dataclass(frozen=True)
class _Target:
    """要更新的文件與它的來源、知識庫內的原檔。"""

    item: Item
    category_name: str
    source: Path
    stored: ItemFile
    final: Path
    doc_type: DocType


async def _target(db: AsyncSession, item_id: int) -> _Target:
    item = await db.get(Item, item_id, populate_existing=True)
    if item is None or item.kind != "document" or not item.files:
        raise NotFoundError("找不到這個項目")
    if not item.source_dir or not item.source_prefix:
        raise ConflictError("這個項目沒有來源紀錄,無法更新")
    category = await db.get(Category, item.category_id)
    if category is None:
        raise NotFoundError("找不到這個項目的分類")
    stored = item.files[0]
    return _Target(
        item,
        category.name,
        Path(item.source_dir) / item.source_prefix,
        stored,
        layout.item_file_path(category.name, item.title, stored.role),
        doc_scan.SUPPORTED_EXTENSIONS[os.path.splitext(item.source_prefix)[1].lower()],
    )


async def _replace_file(
    db: AsyncSession, target: _Target, data: bytes, write_pages: Callable[[str], Awaitable[None]] | None = None
) -> Item:
    """以來源目前的檔覆寫知識庫原檔並更新紀錄;`write_pages` 與它同一個交易。失敗 → 檔案與紀錄不變。"""
    item, source, final = target.item, target.source, target.final
    temp = layout.temp_path(final)
    copied = await _stage_copy(source, temp, data)
    recorded_at, recorded_source = await asyncio.to_thread(
        doc_scan.recorded_at_of, source.parent, source, source.name
    )

    pairs = [(temp, final)]
    if final.exists():
        pairs.insert(0, (final, final.with_name(final.name + PKB_BAK_SUFFIX)))
    op_id = uuid.uuid4().hex
    await asyncio.to_thread(kb_files.apply_renames, op_id, pairs, [temp])

    target.stored.size_bytes = copied.size
    target.stored.sha256 = copied.sha256
    item.recorded_at = recorded_at
    item.recorded_at_source = recorded_source
    item.source_changed = False
    try:
        if write_pages is not None:
            await write_pages(copied.sha256)
        await db.commit()
    except BaseException:
        await db.rollback()
        await asyncio.to_thread(kb_files.undo, op_id)
        raise
    await asyncio.to_thread(kb_files.mark_committed, op_id)
    await asyncio.to_thread(kb_files.finish, op_id)
    await db.refresh(item)
    return item


# --- PDF 更新:使用者改過的頁依畫面配對到新檔(pdf-ocr D8) ---


@dataclass(frozen=True)
class _UserPage:
    """使用者改過的一頁(修正過文字或手動轉過)。"""

    pdf_page: int
    text: str | None  # 修正的文字;沒修正過為 None
    rotation: int | None  # 手動角度;沒轉過為 None


async def _user_pages(db: AsyncSession, item_id: int) -> list[_UserPage]:
    return [
        _UserPage(
            row.pdf_page,
            (row.text or "") if row.edited else None,
            row.rotation if row.rotation_manual else None,
        )
        for row in await store.pages(db, item_id)
        if row.edited or row.rotation_manual
    ]


def _lost(modified: list[_UserPage], mapping: dict[int, int]) -> list[int]:
    return [p.pdf_page for p in modified if p.text is not None and p.pdf_page not in mapping]


async def _read_optional(path: Path) -> bytes:
    try:
        return await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError:
        return b""


async def _mapping(old: bytes, new: bytes, old_sha: str, new_sha: str) -> dict[int, int]:
    return await relocate.page_mapping(old, new, (old_sha, new_sha))


async def _write_pages(
    db: AsyncSession,
    item_id: int,
    file_sha256: str,
    planned: plan.Plan,
    modified: list[_UserPage],
    mapping: dict[int, int],
) -> None:
    await plan.apply_plan(db, item_id, file_sha256, planned)
    for old in modified:
        new_page = mapping.get(old.pdf_page)
        row = None if new_page is None else await store.page(db, item_id, new_page)
        if row is None:
            continue
        if old.rotation is not None:
            row.rotation, row.rotation_manual = old.rotation, True
        if old.text is not None:
            row.text, row.edited, row.status = old.text, True, "done"
    await store.refresh_hash(db, item_id)
    await store.refresh_offset(db, item_id)


async def _needs_matching(db: AsyncSession, item_id: int, modified: list[_UserPage]) -> bool:
    """更新時要不要比對頁面:有改過的頁、有錄音連到它、或有手動位移(page-links D7)。條件只在這裡。"""
    if modified or await page_links.linked_recordings(db, item_id):
        return True
    found = await store.document(db, item_id)
    return found is not None and found.page_offset_manual


async def _write_update(
    db: AsyncSession,
    item_id: int,
    file_sha256: str,
    planned: plan.Plan,
    modified: list[_UserPage],
    mapping: dict[int, int],
    *,
    replaced: bool,
) -> None:
    """換掉頁資料;內容真的換過時,頁次連結與手動位移在同一個交易跟著走。"""
    found = await store.document(db, item_id)
    before = (
        None
        if found is None or not replaced
        else page_links.OldPdf(found.page_offset, found.page_offset_manual, found.page_count)
    )
    await _write_pages(db, item_id, file_sha256, planned, modified, mapping)
    if before is not None:
        await page_links.apply_page_map(db, item_id, mapping, before)


async def preview_update(db: AsyncSession, item_id: int) -> list[int]:
    """按更新之前就知道哪幾頁(舊 PDF 頁碼)的修正會失去。只讀不寫。"""
    async with kb_lock():
        item = await db.get(Item, item_id)
        if item is None:
            raise NotFoundError("找不到這個項目")
        if item.kind != "document" or item.doc_type != "pdf":
            return []
        target = await _target(db, item_id)
        modified = await _user_pages(db, item_id)
        if not any(p.text is not None for p in modified):
            return []
        old = await _read_optional(target.final)
    data = await _read_source_bytes(target.source)
    old_sha, new_sha = hashlib.sha256(old).hexdigest(), hashlib.sha256(data).hexdigest()
    if old_sha == new_sha:
        return []
    return _lost(modified, await _mapping(old, data, old_sha, new_sha))


async def _update_pdf(db: AsyncSession, item_id: int, confirmed: list[int]) -> Item:
    for _attempt in range(MATCH_ATTEMPTS):
        async with kb_lock():
            target = await _target(db, item_id)
            stored_sha = target.stored.sha256
            modified = await _user_pages(db, item_id)
            needed = await _needs_matching(db, item_id, modified)
            old = await _read_optional(target.final)
        data = await _read_source_bytes(target.source)
        _notes, planned = await _extract_notes(data, "pdf")
        assert planned is not None
        old_sha, new_sha = hashlib.sha256(old).hexdigest(), hashlib.sha256(data).hexdigest()
        mapping: dict[int, int] | None = None
        if needed and old_sha != new_sha:
            mapping = await _mapping(old, data, old_sha, new_sha)  # 比對期間不持有任何鎖
        async with kb_lock():
            target = await _target(db, item_id)
            if target.stored.sha256 != stored_sha:
                raise ConflictError(REASON_CHANGED)
            async with store.pages_lock(), page_links.links_lock():
                current = await _user_pages(db, item_id)  # 比對期間新存的修正也會移動
                unchanged = old_sha == new_sha and await store.document(db, item_id) is not None
                if unchanged:
                    return await _replace_file(db, target, data)
                if mapping is None and old_sha != new_sha and await _needs_matching(db, item_id, current):
                    continue  # 原本不必比對、期間才出現修正或連結:放開鎖回去比對
                if mapping is None:  # 沒有修正,或只是替同一份內容建立頁資料
                    mapping = {p.pdf_page: p.pdf_page for p in current}
                if not set(_lost(current, mapping)) <= set(confirmed):
                    raise ConflictError(REASON_LOST_PAGES)

                async def write(file_sha256: str, pages: plan.Plan = planned,
                                kept: list[_UserPage] = current, moved: dict[int, int] = mapping,
                                replaced: bool = old_sha != new_sha) -> None:
                    await _write_update(db, item_id, file_sha256, pages, kept, moved, replaced=replaced)

                return await _replace_file(db, target, data, write)
    raise ConflictError(REASON_CHANGED)


async def update_document(db: AsyncSession, item_id: int, confirmed: list[int] | None = None) -> Item:
    """以來源目前的檔案覆寫知識庫內的原檔;抽取失敗或來源不在 → ConflictError,檔案與紀錄不變。

    `confirmed`:使用者看過「這幾頁的修正會清除」並確認的舊 PDF 頁碼;實際會失去的超出它就不更新。
    """
    async with kb_lock():
        target = await _target(db, item_id)
        if target.doc_type != "pdf":
            data = await _read_source_bytes(target.source)
            await _extract_notes(data, target.doc_type)
            return await _replace_file(db, target, data)
    return await _update_pdf(db, item_id, confirmed or [])
