"""逐頁決定文字從哪裡來(pdf-ocr D2),以及抽取規則改版後的重判(D3)。"""

import asyncio
import hashlib
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DocPage, PdfDocument
from app.services.documents import pdf_render
from app.services.documents.extract_pdf import read_pdf_pages
from app.services.documents.model import ExtractError, PdfPage
from app.services.documents.recognition import store
from app.services.index import doc_segmenter

REASON_EMPTY = "這份文件沒有文字"
REASON_UNREADABLE = "無法讀取這份 PDF:找不到可以轉成圖片的頁面"


@dataclass(frozen=True)
class PagePlan:
    pdf_page: int
    source: str  # text / ocr / blank
    status: str  # done / pending
    printed_page: int | None


@dataclass(frozen=True)
class Plan:
    pages: list[PagePlan]


async def plan_pages(data: bytes) -> Plan:
    """頁數以 pdfium 為準;pdfminer 少給的頁當作沒有文字。全部空白或整份打不開 → ExtractError。"""
    layer = await asyncio.to_thread(read_pdf_pages, data)
    try:
        count = await pdf_render.page_count(data)
    except pdf_render.RenderError:
        if not any(p.kind == "ok" for p in layer):
            raise ExtractError(REASON_UNREADABLE) from None
        count = len(layer)
    pages: list[PagePlan] = []
    for pdf_page in range(1, count + 1):
        found = layer[pdf_page - 1] if pdf_page <= len(layer) else PdfPage([], "empty", False, None)
        if found.kind == "ok":
            pages.append(PagePlan(pdf_page, "text", "done", found.printed_page))
        # 只對「沒有文字也沒看到圖片」的頁算繪:整本掃描檔不付這個成本
        elif found.kind == "empty" and not found.has_image and await pdf_render.is_blank(data, pdf_page):
            pages.append(PagePlan(pdf_page, "blank", "done", None))
        else:
            pages.append(PagePlan(pdf_page, "ocr", "pending", None))
    if all(p.source == "blank" for p in pages):
        raise ExtractError(REASON_EMPTY)
    return Plan(pages)


def current_rule() -> str:
    """建立計畫時的抽取規則版本(D3)。"""
    return doc_segmenter.PDF_SEGMENTER


async def apply_plan(db: AsyncSession, item_id: int, file_sha256: str, planned: Plan) -> None:
    """建立或整份換掉一份 PDF 的頁資料(在呼叫端的交易裡)。使用者指定的位移保留。"""
    found = await store.document(db, item_id)
    if found is None:
        found = PdfDocument(item_id=item_id)
        db.add(found)
    found.file_sha256 = file_sha256
    found.page_count = len(planned.pages)
    found.plan_rule = current_rule()
    found.content_sha256 = ""
    revision = max((row.revision for row in await store.pages(db, item_id)), default=-1) + 1
    await store.delete_pages(db, item_id)
    await db.flush()
    db.add_all(
        DocPage(
            item_id=item_id,
            pdf_page=p.pdf_page,
            source=p.source,
            status=p.status,
            printed_page=p.printed_page,
            revision=revision,
        )
        for p in planned.pages
    )
    await db.flush()
    await store.refresh_offset(db, item_id)


async def reclassify(db: AsyncSession, item_id: int, data: bytes) -> None:
    """抽取規則改版:已有結果的頁不動,還沒有結果的照新規則。不算繪(啟動時不去踩壞檔)。"""
    layer = await asyncio.to_thread(read_pdf_pages, data)
    async with store.pages_lock():
        found = await store.document(db, item_id)
        # 讀檔之後原檔可能已經更新:舊檔的文字層不可套到新檔的頁上
        if found is None or found.file_sha256 != hashlib.sha256(data).hexdigest():
            return
        for row in await store.pages(db, item_id):
            usable = row.pdf_page <= len(layer) and layer[row.pdf_page - 1].kind == "ok"
            has_result = row.edited or (row.source == "ocr" and row.status == "done")
            if has_result:
                continue
            if usable and row.source == "ocr":
                row.source, row.status, row.text = "text", "done", None
                row.error_code = row.error_message = None
                row.printed_page = layer[row.pdf_page - 1].printed_page
                row.revision += 1
            elif not usable and row.source == "text":
                row.source, row.status, row.printed_page = "ocr", "pending", None
                row.revision += 1
        found.plan_rule = doc_segmenter.PDF_SEGMENTER
        await store.refresh_hash(db, item_id)
        await store.refresh_offset(db, item_id)
        await db.commit()
