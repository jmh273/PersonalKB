"""設定端點:只做 HTTP 的事;邏輯在 app.services.settings。"""

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.llm.pricing import is_stale
from app.routers._errors import to_http
from app.schemas.settings import (
    KbDirRead,
    KbDirWrite,
    KeyRead,
    KeyWrite,
    PriceRowRead,
    SettingsPatch,
    SettingsRead,
)
from app.services import settings as service
from app.services.index import jobs
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(prefix="/settings", tags=["settings"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


def _stale(checked_on: str) -> bool:
    try:
        return is_stale(checked_on, date.today())
    except ValueError:
        return True  # 存的日期壞掉:當成需要重查


async def build_settings(db: AsyncSession) -> SettingsRead:
    status = await service.key_status(db)
    models = await service.get_models(db)
    info = await service.kb_dir_info(db)
    return SettingsRead(
        key=KeyRead(state=status.state, last4=status.last4),
        text_model=models.text_model,
        embedding_model=models.embedding_model,
        prices=[
            PriceRowRead(
                model=p.model,
                input=p.input,
                output=p.output,
                checked_on=p.checked_on,
                stale=_stale(p.checked_on),
            )
            for p in models.prices
        ],
        kb_dir=KbDirRead(path=info.path, source=info.source, item_count=info.item_count),
    )


@router.get("/", response_model=SettingsRead)
async def read_settings(db: AsyncSession = Depends(get_db)) -> SettingsRead:
    try:
        return await build_settings(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.patch("/", response_model=SettingsRead)
async def update_settings(payload: SettingsPatch, db: AsyncSession = Depends(get_db)) -> SettingsRead:
    try:
        await service.update_models(
            db,
            text_model=payload.text_model,
            embedding_model=payload.embedding_model,
            prices=None if payload.prices is None else [p.model_dump() for p in payload.prices],
        )
        return await build_settings(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.put("/key", response_model=SettingsRead)
async def save_key(payload: KeyWrite, db: AsyncSession = Depends(get_db)) -> SettingsRead:
    try:
        await service.save_key(db, payload.key)
        retry_ids = await jobs.key_failure_item_ids(db)
        result = await build_settings(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    jobs.kick(retry_ids)  # 先前因為沒有金鑰、金鑰無效或解不開而失敗的項目,現在重試
    return result


@router.delete("/key", response_model=SettingsRead)
async def delete_key(db: AsyncSession = Depends(get_db)) -> SettingsRead:
    await service.delete_key(db)
    return await build_settings(db)


@router.put("/kb-dir", response_model=SettingsRead)
async def change_kb_dir(payload: KbDirWrite, db: AsyncSession = Depends(get_db)) -> SettingsRead:
    try:
        await service.change_kb_dir(db, payload.path)
        return await build_settings(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc
