"""辨識的狀態與使用者的動作(pdf-ocr D6、D7、D8)。不碰 FastAPI。

寫入的取鎖順序固定 `kb_lock` → `pages_lock`。還沒有頁資料的 PDF(升級前匯入),第一次寫入時先建立
計畫,它的掃描頁也因此開始辨識;只讀取不建立。
"""

import asyncio
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DocPage, Item
from app.schemas.recognition import (
    PageRead,
    RecognitionItem,
    RecognitionStateName,
    RecognitionStatus,
)
from app.services.documents import doc_view, pdf_render
from app.services.documents.extract_pdf import page_list
from app.services.documents.model import ExtractError
from app.services.documents.recognition import plan, store, worker
from app.services.index import jobs
from app.services.library.errors import ConflictError, NotFoundError
from app.services.library.locks import kb_lock
from app.services.ocr import service as ocr

MAX_TEXT = 200_000
_SURROGATES = re.compile(r"[\ud800-\udfff]")  # 單獨的代理字元寫不進資料庫
REASON_NOT_PDF = "這份文件不是 PDF"
REASON_EDITED = "這一頁有修正的文字,重新辨識會取代它"
REASON_START_FAILED = "辨識元件無法啟動"
REASON_FILE_REPLACED = "知識庫內的檔案已被更換,請重新匯入或更新"
REASON_FILE_MISSING = "找不到知識庫內的檔案"
REASON_PLAN_STALE = "檔案在讀取期間變動了,請再試一次"
# 元件狀態碼 → 顯示的原因;maintenance 是暫時的,不算不可用
UNAVAILABLE_REASONS = {
    "not_installed": "需要辨識元件",
    "incompatible": "需要更新辨識元件",
    "broken": "需要重新下載辨識元件",
    "unsupported": "這個環境不能辨識掃描頁",
}


def _component_code() -> str | None:
    """元件不可用的狀態碼;可用(含維護中)回 None。"""
    found = ocr.availability()
    if found.available or found.code == "maintenance":
        return None
    return found.code


def _require_component() -> None:
    code = _component_code()
    if code is not None:
        raise ConflictError(UNAVAILABLE_REASONS.get(code, UNAVAILABLE_REASONS["not_installed"]))


def normalize_text(text: str) -> str:
    text = _SURROGATES.sub("", text.replace("\x00", ""))
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip()


async def start_pending(db: AsyncSession, item_ids: Iterable[int]) -> None:
    """匯入或更新之後:清掉舊的停下狀態,有待辨識頁的排進辨識。"""
    pending = set(await store.pending_item_ids(db))
    for item_id in item_ids:
        worker.forget(item_id)
        if item_id in pending:
            worker.enqueue(item_id)


# --- 狀態 ---


async def status(db: AsyncSession) -> RecognitionStatus:
    code = _component_code()
    query = select(DocPage.item_id).where(DocPage.status.in_(store.UNFINISHED)).distinct().order_by(DocPage.item_id)
    items: list[RecognitionItem] = []
    for item_id in (await db.execute(query)).scalars():
        items.append(_item_status(item_id, await store.pages(db, item_id), code))
    return RecognitionStatus(component_ready=code is None, items=items)


def _item_status(item_id: int, rows: list[DocPage], code: str | None) -> RecognitionItem:
    scanned = [r for r in rows if r.source == "ocr"]
    done = sum(r.status not in ("pending", "rendering") for r in scanned)
    state: RecognitionStateName = "queued"
    reason: str | None = None
    needs_component = False
    stop = worker.stop_reason(item_id)
    if any(r.status in ("pending", "rendering") for r in rows):
        if stop == worker.STOP_FILE_REPLACED:
            state, reason = "stopped", REASON_FILE_REPLACED
        elif stop == worker.STOP_FILE_MISSING:
            state, reason = "stopped", REASON_FILE_MISSING
        elif stop == worker.STOP_START_FAILED:
            state, reason = "stopped", REASON_START_FAILED
        elif code is not None:
            state, reason = "waiting", UNAVAILABLE_REASONS.get(code, UNAVAILABLE_REASONS["not_installed"])
            needs_component = code != "unsupported"
        elif worker.current_item() == item_id:
            state = "running"
    else:
        failed = [r.pdf_page for r in rows if r.status == "failed"]
        state, reason = "failed", f"辨識失敗:{page_list(failed)}"
    return RecognitionItem(
        item_id=item_id,
        state=state,
        done=done,
        total=len(scanned),
        reason=reason,
        needs_component=needs_component,
    )


# --- 單頁 ---


@dataclass(frozen=True)
class _Pdf:
    item: Item
    path: Path


async def _pdf(db: AsyncSession, item_id: int) -> _Pdf:
    item, doc_type, path = await doc_view.document_file(db, item_id)
    if doc_type != "pdf":
        raise NotFoundError(REASON_NOT_PDF)
    return _Pdf(item, path)


async def _read(path: Path) -> bytes:
    try:
        return await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError as exc:
        raise NotFoundError(f"找不到檔案:{path.name}") from exc
    except OSError as exc:
        raise ConflictError(f"無法讀取檔案 {path.name}:{exc.strerror or exc}") from exc


def _no_page(page_count: int) -> NotFoundError:
    return NotFoundError(f"這份 PDF 共 {page_count} 頁")


def image_version(file_sha256: str, rotation: int) -> str:
    return f"{file_sha256[:12]}-{rotation}"


async def read_page(db: AsyncSession, item_id: int, pdf_page: int) -> PageRead:
    target = await _pdf(db, item_id)
    _item, _doc_type, loaded = await doc_view.load(db, item_id)
    if not 1 <= pdf_page <= len(loaded.pages):
        raise _no_page(len(loaded.pages))
    view = loaded.pages[pdf_page - 1]
    row = await store.page(db, item_id, pdf_page)
    if row is not None and row.text is not None:
        text = row.text
    else:
        text = "\n".join(line.text for line in loaded.extracted.lines if line.page == pdf_page)
    rotation = 0 if row is None else row.rotation
    return PageRead(
        page=pdf_page,
        page_count=len(loaded.pages),
        state=view.state,
        text=text,
        edited=row is not None and row.edited,
        rotation=rotation,
        image_version=image_version(target.item.files[0].sha256, rotation),
        reason=view.reason,
    )


async def page_image(db: AsyncSession, item_id: int, pdf_page: int) -> tuple[bytes, str]:
    """(JPEG, 目前的版本字串)。"""
    target = await _pdf(db, item_id)
    data = await _read(target.path)
    row = await store.page(db, item_id, pdf_page)
    rotation = 0 if row is None else row.rotation
    version = image_version(target.item.files[0].sha256, rotation)
    try:
        count = await pdf_render.page_count(data)
        if not 1 <= pdf_page <= count:
            raise _no_page(count)
        image = await pdf_render.render_page(data, pdf_page, pdf_render.VIEW_DPI, rotation)
    except pdf_render.RenderError as exc:
        raise ConflictError("這一頁無法轉成圖片") from exc
    return await asyncio.to_thread(pdf_render.encode_jpeg, image), version


# --- 給其他功能:沒有頁資料的 PDF 建立計畫(page-links D8)---


@dataclass(frozen=True)
class PlanDraft:
    """算好、還沒寫入的計畫。"""

    item_id: int
    file_sha256: str  # 算計畫時紀錄上的原檔雜湊:寫入前比對
    data_sha256: str
    planned: plan.Plan


async def draft_plan(db: AsyncSession, item_id: int) -> PlanDraft | None:
    """讀原檔(讀不到丟 ConflictError);沒有頁資料時算出計畫。很慢,呼叫端 MUST NOT 持有任何鎖。"""
    target = await _pdf(db, item_id)
    file_sha256 = target.item.files[0].sha256
    try:
        data = await _read(target.path)
    except NotFoundError as exc:
        raise ConflictError(exc.message) from exc
    if await store.document(db, item_id) is not None:
        return None
    try:
        planned = await plan.plan_pages(data)
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc
    return PlanDraft(item_id, file_sha256, hashlib.sha256(data).hexdigest(), planned)


async def save_plan(db: AsyncSession, draft: PlanDraft) -> bool:
    """呼叫端持有 `pages_lock`、負責提交。期間已經有頁資料就什麼都不做(不可蓋掉使用者的修正)。"""
    if await store.document(db, draft.item_id) is not None:
        return False
    current = await db.get(Item, draft.item_id, populate_existing=True)
    if current is None or not current.files or current.files[0].sha256 != draft.file_sha256:
        raise ConflictError(REASON_PLAN_STALE)
    await plan.apply_plan(db, draft.item_id, draft.data_sha256, draft.planned)
    return True


# --- 寫入(呼叫端持有 kb_lock)---


async def _ensure_planned(db: AsyncSession, target: _Pdf) -> bool:
    """沒有頁資料就建立(在呼叫端的交易裡,呼叫端持有 `pages_lock`);回傳是否剛建立。"""
    if await store.document(db, target.item.id) is not None:
        return False
    data = await _read(target.path)
    try:
        planned = await plan.plan_pages(data)
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc
    await plan.apply_plan(db, target.item.id, hashlib.sha256(data).hexdigest(), planned)
    return True


async def _row(db: AsyncSession, item_id: int, pdf_page: int) -> DocPage:
    row = await store.page(db, item_id, pdf_page)
    if row is None:
        found = await store.document(db, item_id)
        raise _no_page(0 if found is None else found.page_count)
    return row


def _clear_error(row: DocPage) -> None:
    row.error_code = row.error_message = None


async def _finish(db: AsyncSession, item_id: int) -> None:
    await store.refresh_hash(db, item_id)
    await store.refresh_offset(db, item_id)
    await db.commit()


def _after_write(item_id: int, start: bool) -> None:
    if start:
        worker.enqueue(item_id)
    jobs.kick([item_id])


async def save_page(db: AsyncSession, item_id: int, pdf_page: int, text: str) -> None:
    """儲存修正。與目前的文字相同時什麼都不寫、不觸發索引。

    例外:待辨識或失敗、沒修正過的頁存空白,是使用者確認這一頁沒有文字,要寫入。
    """
    value = normalize_text(text)
    async with kb_lock():
        current = await read_page(db, item_id, pdf_page)
        if value == normalize_text(current.text):
            found = await store.page(db, item_id, pdf_page)
            if value or found is None or found.edited or found.status not in store.UNFINISHED:
                return
        target = await _pdf(db, item_id)
        async with store.pages_lock():
            created = await _ensure_planned(db, target)
            row = await _row(db, item_id, pdf_page)
            row.text, row.edited, row.status = value, True, "done"
            row.revision += 1
            _clear_error(row)
            await _finish(db, item_id)
    _after_write(item_id, created)


async def set_rotation(db: AsyncSession, item_id: int, pdf_page: int, rotation: int) -> None:
    async with kb_lock():
        target = await _pdf(db, item_id)
        async with store.pages_lock():
            created = await _ensure_planned(db, target)
            row = await _row(db, item_id, pdf_page)
            changed = not row.rotation_manual or row.rotation != rotation
            again = changed and row.source == "ocr" and not row.edited
            if changed:
                row.rotation, row.rotation_manual = rotation, True
                row.revision += 1
            if again:
                row.status = "pending"
                _clear_error(row)
            await _finish(db, item_id)
    if again:
        worker.enqueue(item_id, priority_page=pdf_page)
    if changed or created:
        _after_write(item_id, created)


async def recognize_page(db: AsyncSession, item_id: int, pdf_page: int, overwrite_edited: bool) -> None:
    """單頁一律用 OCR(即使有文字層);舊文字保留到新結果回來。"""
    _require_component()
    async with kb_lock():
        target = await _pdf(db, item_id)
        async with store.pages_lock():
            await _ensure_planned(db, target)
            row = await _row(db, item_id, pdf_page)
            if row.edited and not overwrite_edited:
                raise ConflictError(REASON_EDITED)
            row.source, row.status, row.edited = "ocr", "pending", False
            row.revision += 1
            _clear_error(row)
            await _finish(db, item_id)
    worker.retry(item_id)
    worker.enqueue(item_id, priority_page=pdf_page)
    jobs.kick([item_id])


async def recognize_document(db: AsyncSession, item_id: int, scope: str) -> None:
    """`all`:沒修正過的頁重新分流;`failed`:只把失敗的頁放回等待(元件不可用也可以)。"""
    if scope == "all":
        _require_component()
    async with kb_lock():
        target = await _pdf(db, item_id)
        async with store.pages_lock():
            created = await _ensure_planned(db, target)
            if scope == "failed":
                for row in await store.pages(db, item_id):
                    if row.status == "failed":
                        row.status = "pending"
                        row.revision += 1
                        _clear_error(row)
            elif not created:
                await _replan(db, target)
            await _finish(db, item_id)
    worker.retry(item_id)
    jobs.kick([item_id])


async def _replan(db: AsyncSession, target: _Pdf) -> None:
    data = await _read(target.path)
    try:
        planned = await plan.plan_pages(data)
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc
    item_id = target.item.id
    found = await store.document(db, item_id)
    assert found is not None
    rows = {row.pdf_page: row for row in await store.pages(db, item_id)}
    for new in planned.pages:
        row = rows.pop(new.pdf_page, None)
        if row is None:
            db.add(
                DocPage(
                    item_id=item_id,
                    pdf_page=new.pdf_page,
                    source=new.source,
                    status=new.status,
                    printed_page=new.printed_page,
                )
            )
            continue
        if row.edited:
            continue
        if new.source == "ocr":
            if row.source != "ocr":
                row.text = None
            row.source, row.status = "ocr", "pending"  # 舊的辨識文字留到新結果回來
        else:
            row.source, row.status, row.text = new.source, new.status, None
            row.printed_page = new.printed_page
        if not row.rotation_manual:
            row.rotation = 0
        row.revision += 1
        _clear_error(row)
    for row in rows.values():  # 檔案被換成頁數較少的
        await db.delete(row)
    found.file_sha256 = hashlib.sha256(data).hexdigest()
    found.page_count = len(planned.pages)
    found.plan_rule = plan.current_rule()
