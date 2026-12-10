"""業務邏輯。判準:能不能在沒有 request 物件的情況下呼叫它。不能,就是邏輯漏進 router 了。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Item


async def create_item(db: AsyncSession, name: str) -> Item:
    item = Item(name=name)
    db.add(item)
    await db.commit()
    # server_default 產生的欄位(created_at)要 refresh 才讀得到;expire_on_commit=False 時不會自動重讀。
    await db.refresh(item)
    return item


async def list_items(db: AsyncSession) -> list[Item]:
    result = await db.execute(select(Item).order_by(Item.id))
    return list(result.scalars())


async def get_item(db: AsyncSession, item_id: int) -> Item | None:
    return await db.get(Item, item_id)
