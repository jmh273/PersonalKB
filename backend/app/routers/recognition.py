"""PDF 辨識與修正端點:只做 HTTP 的事;邏輯在 app.services.documents.recognition。"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.recognition import (
    DocumentRecognize,
    PageRead,
    PageRecognize,
    PageSave,
    RecognitionStatus,
    RotationSave,
)
from app.services.documents.recognition import service
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(tags=["recognition"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)
CACHE_VERSIONED = "private, max-age=31536000, immutable"


@router.get("/recognition/", response_model=RecognitionStatus)
async def recognition_status(db: AsyncSession = Depends(get_db)) -> RecognitionStatus:
    return await service.status(db)


@router.get("/items/{item_id}/pages/{page}", response_model=PageRead)
async def read_page(item_id: int, page: int, db: AsyncSession = Depends(get_db)) -> PageRead:
    try:
        return await service.read_page(db, item_id, page)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.get("/items/{item_id}/pages/{page}/image")
async def page_image(item_id: int, page: int, v: str = "", db: AsyncSession = Depends(get_db)) -> Response:
    try:
        data, version = await service.page_image(db, item_id, page)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    cache = CACHE_VERSIONED if v == version else "no-store"
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": cache})


@router.put("/items/{item_id}/pages/{page}", status_code=204)
async def save_page(item_id: int, page: int, payload: PageSave, db: AsyncSession = Depends(get_db)) -> Response:
    if len(service.normalize_text(payload.text)) > service.MAX_TEXT:
        raise HTTPException(status_code=422, detail=f"文字太長,最多 {service.MAX_TEXT:,} 字")
    try:
        await service.save_page(db, item_id, page, payload.text)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)


@router.put("/items/{item_id}/pages/{page}/rotation", status_code=204)
async def set_rotation(
    item_id: int, page: int, payload: RotationSave, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        await service.set_rotation(db, item_id, page, payload.rotation)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)


@router.put("/items/{item_id}/pages/{page}/recognition", status_code=202)
async def recognize_page(
    item_id: int, page: int, payload: PageRecognize, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        await service.recognize_page(db, item_id, page, payload.overwrite_edited)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=202)


@router.put("/items/{item_id}/recognition", status_code=202)
async def recognize_document(
    item_id: int, payload: DocumentRecognize, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        await service.recognize_document(db, item_id, payload.scope)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=202)
