"""端點只做 HTTP 的事(解析、狀態碼);業務邏輯在 app.services。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas import ItemCreate, ItemRead
from app.services import items as items_service

router = APIRouter(prefix="/items", tags=["items"])


@router.post("/", response_model=ItemRead, status_code=201)
async def create_item(payload: ItemCreate, db: AsyncSession = Depends(get_db)) -> ItemRead:
    item = await items_service.create_item(db, payload.name)
    return ItemRead.model_validate(item)


@router.get("/", response_model=list[ItemRead])
async def list_items(db: AsyncSession = Depends(get_db)) -> list[ItemRead]:
    return [ItemRead.model_validate(item) for item in await items_service.list_items(db)]


@router.get("/{item_id}", response_model=ItemRead)
async def read_item(item_id: int, db: AsyncSession = Depends(get_db)) -> ItemRead:
    item = await items_service.get_item(db, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="item not found")
    return ItemRead.model_validate(item)
