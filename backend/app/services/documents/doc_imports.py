"""文件的匯入、來源比對與覆寫更新(design D3、D6)。

這裡協調資料庫與檔案,但自己不寫檔:所有寫入走 kb_files。來源資料夾永遠只讀。
抽取在複製之前做、用讀進記憶體的同一份位元組;複製後比對雜湊,不同 → 來源在兩次讀之間被改,該檔失敗並回滾。
"""

import asyncio
import hashlib
import os
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item, ItemFile
from app.schemas.documents import DocImportResult, DocScanResponse, DocSourceFile
from app.services.documents import doc_names, doc_scan
from app.services.documents.doc_scan import DocFile, ExistingDoc
from app.services.documents.extract import extract_document
from app.services.documents.model import DocType, ExtractedDoc, ExtractError
from app.services.library import kb_files, layout
from app.services.library.errors import ConflictError, InvalidInputError, NotFoundError
from app.services.library.kb_location import kb_root
from app.services.library.locks import kb_lock
from app.services.library.names import name_key
from app.services.library.roles import PKB_BAK_SUFFIX, doc_role_of
from app.services.library.source_scan import SourceError

REASON_VANISHED = "讀取時來源檔正在變動,請再試一次"
REASON_PATH_TOO_LONG = "知識庫內的路徑會超過 Windows 260 字元上限,請把檔名改短後再匯入"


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


async def _scan_folder(db: AsyncSession, raw_path: str) -> doc_scan.DocScan:
    existing = await _existing_documents(db)
    try:
        return await asyncio.to_thread(doc_scan.scan_documents, raw_path, kb_root(), existing)
    except SourceError as exc:
        raise InvalidInputError(str(exc)) from exc


async def scan(db: AsyncSession, raw_path: str) -> DocScanResponse:
    """讀取來源:列出支援的檔與狀態,並把已匯入各檔的比對結果寫回 items.source_changed。"""
    result = await _scan_folder(db, raw_path)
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


def _warning(extracted: ExtractedDoc, original_name: str, adjusted: bool) -> str | None:
    parts = list(extracted.warnings)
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


async def _read_source(source: Path, filename: str) -> bytes:
    """更新用:讀來源並確認抽得出文字;來源不在或抽取失敗 → ConflictError(說明原因)。"""
    try:
        data = await asyncio.to_thread(source.read_bytes)
    except FileNotFoundError as exc:
        raise ConflictError(f"來源檔不存在:{source}") from exc
    except OSError as exc:
        raise ConflictError(f"無法讀取來源檔 {source}:{exc.strerror or exc}") from exc
    doc_type: DocType = doc_scan.SUPPORTED_EXTENSIONS[os.path.splitext(filename)[1].lower()]
    try:
        await asyncio.to_thread(extract_document, data, doc_type)
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc
    return data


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
    try:
        extracted = await asyncio.to_thread(extract_document, data, info.doc_type)
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc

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
        warning=_warning(extracted, info.name, adjusted),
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
    scanned = await _scan_folder(db, source_dir)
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
                    DocImportResult(name=name, item_id=None, title=None, error=_reason_of(exc), warning=None)
                )
    return results


async def update_document(db: AsyncSession, item_id: int) -> Item:
    """以來源目前的檔案覆寫知識庫內的原檔;抽取失敗或來源不在 → ConflictError,檔案與紀錄不變。"""
    async with kb_lock():
        item = await db.get(Item, item_id)
        if item is None or item.kind != "document" or not item.files:
            raise NotFoundError("找不到這個項目")
        if not item.source_dir or not item.source_prefix:
            raise ConflictError("這個項目沒有來源紀錄,無法更新")
        category = await db.get(Category, item.category_id)
        if category is None:
            raise NotFoundError("找不到這個項目的分類")
        source = Path(item.source_dir) / item.source_prefix
        data = await _read_source(source, item.source_prefix)

        stored = item.files[0]
        final = layout.item_file_path(category.name, item.title, stored.role)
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

        stored.size_bytes = copied.size
        stored.sha256 = copied.sha256
        item.recorded_at = recorded_at
        item.recorded_at_source = recorded_source
        item.source_changed = False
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


