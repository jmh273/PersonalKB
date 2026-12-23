"""PDF 的文字層與已存文字(辨識、修正)怎麼組成一份(pdf-ocr D4):唯一的組合點。

`load_document` 給檢視與切段用;匯入與更新只做計畫(`recognition/plan.py`),不組合。
🔴 指紋和內容取自同一次讀取:呼叫端寫入 `LoadedDocument.fingerprint`,不可在用完內容後重算。
"""

import asyncio
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DocPage, Item
from app.services.documents import pdf_render
from app.services.documents.extract import extract_document
from app.services.documents.extract_pdf import read_pdf_pages
from app.services.documents.model import DocType, ExtractedDoc, Line, PdfPage
from app.services.documents.recognition import store
from app.services.documents.recognition.store import content_sha256 as content_sha256

PageState = Literal["ok", "pending", "failed", "no_text", "blank"]


@dataclass(frozen=True)
class PageView:
    pdf_page: int
    state: PageState
    reason: str | None = None


@dataclass(frozen=True)
class LoadedDocument:
    extracted: ExtractedDoc
    fingerprint: str
    pages: list[PageView] = field(default_factory=list)  # 只有 PDF
    planned: bool = False  # 這份 PDF 有沒有頁資料


def assemble(layer: Sequence[PdfPage], stored: Mapping[int, str]) -> ExtractedDoc:
    """每頁:`stored`(pdf_page → 文字,空字串也算)優先;否則用判為正常的文字層;否則沒有行。

    行號全文件連續、依頁序。沒有任何已存文字時,行與只用文字層的抽取逐字相同。
    """
    lines: list[Line] = []
    for pdf_page in range(1, max([len(layer), *stored]) + 1):
        if pdf_page in stored:
            texts = [t for t in stored[pdf_page].splitlines() if t.strip()]
        elif pdf_page <= len(layer) and layer[pdf_page - 1].kind == "ok":
            texts = layer[pdf_page - 1].lines
        else:
            texts = []
        for text in texts:
            lines.append(Line(no=len(lines) + 1, text=text, page=pdf_page))
    return ExtractedDoc("pdf", lines)


def document_fingerprint(file_sha256: str, content: str) -> str:
    """文件的索引指紋。沒有任何已存文字時維持 `sha256("doc|<原檔>")`,升級不讓既有項目過期。"""
    raw = f"doc|{file_sha256}"
    if content:
        raw += f"|pages|{content}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _view(pdf_page: int, row: DocPage | None, has_lines: bool) -> PageView:
    if row is not None:
        if row.status in ("pending", "rendering"):
            return PageView(pdf_page, "pending")
        if row.status == "failed":
            return PageView(pdf_page, "failed", row.error_message)
        if not has_lines and row.source == "blank" and not row.edited:
            return PageView(pdf_page, "blank")
    return PageView(pdf_page, "ok" if has_lines else "no_text")


async def _page_count(data: bytes, fallback: int) -> int:
    try:
        return await pdf_render.page_count(data)
    except pdf_render.RenderError:
        return fallback


async def load_document(db: AsyncSession, item: Item, path: Path) -> LoadedDocument:
    """讀原檔(讀不到丟 OSError),抽取(抽不出丟 ExtractError),PDF 再併入已存文字。"""
    data = await asyncio.to_thread(path.read_bytes)
    doc_type = cast(DocType, item.doc_type)
    file_sha = item.files[0].sha256 if item.files else ""
    if doc_type != "pdf":
        extracted = await asyncio.to_thread(extract_document, data, doc_type)
        return LoadedDocument(extracted, document_fingerprint(file_sha, ""))
    layer = await asyncio.to_thread(read_pdf_pages, data)
    async with store.pages_lock():  # 文件列與各頁在同一個時間點讀
        found = await store.document(db, item.id)
        rows = {row.pdf_page: row for row in await store.pages(db, item.id)}
    stored = store.stored_texts(list(rows.values()))
    extracted = assemble(layer, stored)
    count = found.page_count if found is not None else await _page_count(data, len(layer))
    with_lines = {line.page for line in extracted.lines}
    return LoadedDocument(
        extracted,
        document_fingerprint(file_sha, store.content_sha256(stored)),
        [_view(n, rows.get(n), n in with_lines) for n in range(1, count + 1)],
        found is not None,
    )
