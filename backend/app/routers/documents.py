"""文件端點:只做 HTTP 的事;邏輯在 app.services.documents。"""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.documents import (
    DocImportRequest,
    DocImportResult,
    DocScanRequest,
    DocScanResponse,
    DocumentRead,
)
from app.services.documents import doc_imports as service
from app.services.documents import doc_view
from app.services.documents.recognition import service as recognition
from app.services.index import jobs
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(tags=["documents"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


@router.post("/imports/documents/scan", response_model=DocScanResponse)
async def scan(payload: DocScanRequest, db: AsyncSession = Depends(get_db)) -> DocScanResponse:
    try:
        return await service.scan(db, payload.paths)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.post("/imports/documents/", response_model=list[DocImportResult])
async def import_documents(
    payload: DocImportRequest, db: AsyncSession = Depends(get_db)
) -> list[DocImportResult]:
    try:
        results = await service.import_documents(db, payload.source_dir, payload.names, payload.category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    # 資料庫提交之後、只有成功的項目:背景切段並補算向量(不等待)。
    imported = [r.item_id for r in results if r.error is None and r.item_id is not None]
    await recognition.start_pending(db, imported)  # 有掃描頁的排進辨識
    jobs.kick(imported)
    return results


@router.get("/items/{item_id}/original")
async def original(item_id: int, db: AsyncSession = Depends(get_db)) -> FileResponse:
    # FileResponse 處理 Range(206、Content-Range);inline 讓瀏覽器內建檢視器直接開啟,而不是下載。
    try:
        path = await doc_view.original_pdf_path(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return FileResponse(
        path, media_type="application/pdf", filename=path.name, content_disposition_type="inline"
    )


@router.get("/items/{item_id}/document", response_model=DocumentRead)
async def read_document(item_id: int, db: AsyncSession = Depends(get_db)) -> DocumentRead:
    try:
        return await doc_view.read_document(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
