"""匯入端點:只做 HTTP 的事;邏輯在 app.services.library.imports。"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.library import ImportRequest, ImportResult, ScanRequest, ScanResponse
from app.services.index import jobs
from app.services.library import imports as service
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(prefix="/imports", tags=["imports"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


@router.post("/scan", response_model=ScanResponse)
async def scan(payload: ScanRequest, db: AsyncSession = Depends(get_db)) -> ScanResponse:
    try:
        return await service.scan(db, payload.paths)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.post("/", response_model=list[ImportResult])
async def import_groups(payload: ImportRequest, db: AsyncSession = Depends(get_db)) -> list[ImportResult]:
    try:
        results = await service.import_groups(db, payload.source_dir, payload.prefixes, payload.category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    # 資料庫提交之後、只有成功的項目:背景切段並補算向量(不等待)。
    jobs.kick([r.item_id for r in results if r.error is None and r.item_id is not None])
    return results
