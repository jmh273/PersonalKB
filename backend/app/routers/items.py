"""項目端點:只做 HTTP 的事;邏輯在 app.services.library。"""

from collections.abc import Sequence

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Item
from app.routers._errors import to_http
from app.schemas.library import ItemMove, ItemRead, TranscriptRead
from app.schemas.recognition import UpdatePreview, UpdateRequest
from app.services.documents import doc_imports
from app.services.documents.recognition import service as recognition
from app.services.documents.recognition import store
from app.services.index import jobs
from app.services.library import imports as imports_service
from app.services.library import items as service
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError
from app.services.library.roles import ROLE_AUDIO

router = APIRouter(prefix="/items", tags=["items"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


async def _read_many(db: AsyncSession, items: Sequence[Item]) -> list[ItemRead]:
    edited = await store.edited_page_counts(db, [item.id for item in items])
    return [
        ItemRead.model_validate(item).model_copy(update={"edited_pages": edited.get(item.id, 0)})
        for item in items
    ]


async def _read_one(db: AsyncSession, item: Item) -> ItemRead:
    return (await _read_many(db, [item]))[0]


@router.get("/", response_model=list[ItemRead])
async def list_items(
    category_id: int | None = None, db: AsyncSession = Depends(get_db)
) -> list[ItemRead]:
    return await _read_many(db, await service.list_items(db, category_id))


@router.get("/{item_id}", response_model=ItemRead)
async def read_item(item_id: int, db: AsyncSession = Depends(get_db)) -> ItemRead:
    try:
        return await _read_one(db, await service.get_item(db, item_id))
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.patch("/{item_id}", response_model=ItemRead)
async def move_item(item_id: int, payload: ItemMove, db: AsyncSession = Depends(get_db)) -> ItemRead:
    try:
        item = await service.move_item(db, item_id, payload.category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    jobs.kick([item.id])  # 嵌入文字的前綴帶分類名,移動後要補算
    return await _read_one(db, item)


@router.delete("/{item_id}", status_code=204)
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        await service.delete_item(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)


@router.post("/{item_id}/update-from-source", response_model=ItemRead)
async def update_from_source(
    item_id: int, payload: UpdateRequest | None = None, db: AsyncSession = Depends(get_db)
) -> ItemRead:
    confirmed = payload.lost_edited_pages if payload is not None else []
    try:
        item = await imports_service.update_from_source(db, item_id, confirmed)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    await recognition.start_pending(db, [item.id])
    jobs.kick([item.id])
    await db.refresh(item)
    return await _read_one(db, item)


@router.post("/{item_id}/update-preview", response_model=UpdatePreview)
async def update_preview(item_id: int, db: AsyncSession = Depends(get_db)) -> UpdatePreview:
    try:
        return UpdatePreview(lost_edited_pages=await doc_imports.preview_update(db, item_id))
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.get("/{item_id}/audio")
async def read_audio(item_id: int, db: AsyncSession = Depends(get_db)) -> FileResponse:
    # FileResponse 處理 Range(206、Content-Range);不要改成整檔 Response。
    try:
        path = await service.role_path(db, item_id, ROLE_AUDIO)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return FileResponse(path, media_type="audio/mpeg")


@router.get("/{item_id}/transcript", response_model=TranscriptRead)
async def read_transcript(item_id: int, db: AsyncSession = Depends(get_db)) -> TranscriptRead:
    try:
        return await service.read_transcript(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
