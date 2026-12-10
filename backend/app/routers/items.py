"""項目端點:只做 HTTP 的事;邏輯在 app.services.library。"""

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.library import ItemMove, ItemRead, TranscriptRead
from app.services.index import jobs
from app.services.library import imports as imports_service
from app.services.library import items as service
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError
from app.services.library.roles import ROLE_AUDIO

router = APIRouter(prefix="/items", tags=["items"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


@router.get("/", response_model=list[ItemRead])
async def list_items(
    category_id: int | None = None, db: AsyncSession = Depends(get_db)
) -> list[ItemRead]:
    return [ItemRead.model_validate(item) for item in await service.list_items(db, category_id)]


@router.get("/{item_id}", response_model=ItemRead)
async def read_item(item_id: int, db: AsyncSession = Depends(get_db)) -> ItemRead:
    try:
        return ItemRead.model_validate(await service.get_item(db, item_id))
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.patch("/{item_id}", response_model=ItemRead)
async def move_item(item_id: int, payload: ItemMove, db: AsyncSession = Depends(get_db)) -> ItemRead:
    try:
        item = await service.move_item(db, item_id, payload.category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    jobs.kick([item.id])  # 嵌入文字的前綴帶分類名,移動後要補算
    return ItemRead.model_validate(item)


@router.delete("/{item_id}", status_code=204)
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        await service.delete_item(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)


@router.post("/{item_id}/update-from-source", response_model=ItemRead)
async def update_from_source(item_id: int, db: AsyncSession = Depends(get_db)) -> ItemRead:
    try:
        item = await imports_service.update_from_source(db, item_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    jobs.kick([item.id])
    return ItemRead.model_validate(item)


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
