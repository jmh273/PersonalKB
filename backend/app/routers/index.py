"""索引端點:只做 HTTP 的事;邏輯在 app.services.index。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.index import (
    EstimateRead,
    IndexGlobalRead,
    IndexItemRead,
    IndexJobRead,
    IndexStatusRead,
)
from app.services.index import jobs, state
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(prefix="/index", tags=["index"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


async def build_status(db: AsyncSession) -> IndexStatusRead:
    queued, running = jobs.queue_snapshot()
    analysis = await state.analyze(db, queued=queued, running=running)
    job = jobs.status()
    return IndexStatusRead(
        global_=IndexGlobalRead(state=analysis.global_state, reason=analysis.global_reason),
        job=IndexJobRead(running=job.running, done=job.done, total=job.total),
        items=[
            IndexItemRead(item_id=info.id, state=info.state, reason=info.reason)
            for info in analysis.items.values()
            if info.state != "ready"
        ],
    )


@router.get("/", response_model=IndexStatusRead, response_model_by_alias=True)
async def read_index(db: AsyncSession = Depends(get_db)) -> IndexStatusRead:
    try:
        return await build_status(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.post("/estimate", response_model=EstimateRead)
async def estimate_index() -> EstimateRead:
    try:
        result = await jobs.estimate()
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return EstimateRead(
        segments=result.segments,
        chars=result.chars,
        tokens=result.tokens,
        model=result.model,
        cost_usd=result.cost_usd,
    )


@router.post("/rebuild", response_model=IndexStatusRead, status_code=202, response_model_by_alias=True)
async def rebuild_index(db: AsyncSession = Depends(get_db)) -> IndexStatusRead:
    try:
        jobs.rebuild()
    except jobs.JobBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return await build_status(db)
