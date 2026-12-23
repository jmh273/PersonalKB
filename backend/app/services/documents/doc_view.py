"""文件原檔與檢視資料(design D9):讀知識庫內的原檔,不寫檔。"""

from pathlib import Path
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item
from app.schemas.documents import DocLine, DocPageNote, DocumentRead
from app.services.documents.item_document import LoadedDocument, load_document
from app.services.documents.model import DocType, ExtractError
from app.services.library import layout
from app.services.library.errors import ConflictError, NotFoundError


async def document_file(db: AsyncSession, item_id: int) -> tuple[Item, DocType, Path]:
    item = await db.get(Item, item_id)
    if item is None:
        raise NotFoundError("找不到這個項目")
    if item.kind != "document" or not item.files:
        raise NotFoundError("這筆不是文件")
    category = await db.get(Category, item.category_id)
    if category is None:
        raise NotFoundError("找不到這個項目的分類")
    doc_type = item.doc_type
    if doc_type is None:
        raise NotFoundError("這筆不是文件")
    path = layout.item_file_path(category.name, item.title, item.files[0].role)
    return item, cast(DocType, doc_type), path


async def original_pdf_path(db: AsyncSession, item_id: int) -> Path:
    """PDF 文件的知識庫原檔路徑;不是 PDF 文件 → 404「這筆沒有可開啟的 PDF 原檔」;檔案不在 → 404(說明檔名)。"""
    item = await db.get(Item, item_id)
    if item is None:
        raise NotFoundError("找不到這個項目")
    if item.kind != "document" or item.doc_type != "pdf":
        raise NotFoundError("這筆沒有可開啟的 PDF 原檔")
    _item, _doc_type, path = await document_file(db, item_id)
    if not path.is_file():
        raise NotFoundError(f"找不到檔案:{path.name}")
    return path


async def load(db: AsyncSession, item_id: int) -> tuple[Item, DocType, LoadedDocument]:
    """檢視資料的來源:錄音 → 404「這筆不是文件」;讀不到或抽取失敗 → 404/409 並說原因。"""
    item, doc_type, path = await document_file(db, item_id)
    try:
        return item, doc_type, await load_document(db, item, path)
    except FileNotFoundError as exc:
        raise NotFoundError(f"找不到檔案:{path.name}") from exc
    except OSError as exc:
        raise ConflictError(f"無法讀取檔案 {path.name}:{exc.strerror or exc}") from exc
    except ExtractError as exc:
        raise ConflictError(exc.reason) from exc


async def read_document(db: AsyncSession, item_id: int) -> DocumentRead:
    item, doc_type, loaded = await load(db, item_id)
    return DocumentRead(
        doc_type=doc_type,
        title=item.title,
        lines=[
            DocLine(no=line.no, text=line.text, page=line.page, heading_level=line.heading_level)
            for line in loaded.extracted.lines
        ],
        pages=[
            DocPageNote(page=v.pdf_page, state=v.state, reason=v.reason)
            for v in loaded.pages
            if v.state == "pending" or v.state == "failed" or v.state == "no_text"
        ],
        page_count=len(loaded.pages) if doc_type == "pdf" else None,
    )
