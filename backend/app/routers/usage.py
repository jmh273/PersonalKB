"""用量端點:只做 HTTP 的事;彙總在 app.services.usage。"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.settings import UsageGroupRead, UsageRead
from app.services import usage as service

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/", response_model=UsageRead)
async def read_usage(db: AsyncSession = Depends(get_db)) -> UsageRead:
    summary = await service.summarize(db)
    return UsageRead(
        by_purpose=[UsageGroupRead(**vars(g)) for g in summary.by_purpose],
        by_model=[UsageGroupRead(**vars(g)) for g in summary.by_model],
        total=UsageGroupRead(**vars(summary.total)),
    )
