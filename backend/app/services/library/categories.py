"""分類:資料庫與資料夾一起動。檔案 I/O 一律走 kb_files(在執行緒裡跑),這裡不自己寫檔。"""

import asyncio

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item
from app.services.graph import store as graph_store
from app.services.library import kb_files
from app.services.library.errors import ConflictError, InvalidInputError, NotFoundError
from app.services.library.kb_files import CategoryDirNotEmptyError, KbFileError
from app.services.library.locks import kb_lock
from app.services.library.names import InvalidNameError, name_key, validate_category_name


def _valid_name(name: str) -> str:
    try:
        return validate_category_name(name)
    except InvalidNameError as exc:
        raise InvalidInputError(str(exc)) from exc


async def _item_counts(db: AsyncSession) -> dict[int, int]:
    rows = await db.execute(select(Item.category_id, func.count()).group_by(Item.category_id))
    return {category_id: count for category_id, count in rows.all()}


async def list_categories(db: AsyncSession) -> list[tuple[Category, int]]:
    result = await db.execute(select(Category).order_by(Category.name_key, Category.id))
    counts = await _item_counts(db)
    return [(category, counts.get(category.id, 0)) for category in result.scalars()]


async def get_category(db: AsyncSession, category_id: int) -> tuple[Category, int]:
    category = await db.get(Category, category_id)
    if category is None:
        raise NotFoundError("找不到這個分類")
    return category, (await _item_counts(db)).get(category.id, 0)


async def _name_taken(db: AsyncSession, key: str, *, except_id: int | None = None) -> bool:
    query = select(Category.id).where(Category.name_key == key)
    if except_id is not None:
        query = query.where(Category.id != except_id)
    return (await db.execute(query)).first() is not None


async def create_category(db: AsyncSession, raw_name: str) -> Category:
    name = _valid_name(raw_name)
    async with kb_lock():
        if await _name_taken(db, name_key(name)):
            raise ConflictError(f"已有同名分類「{name}」(名稱不分大小寫)")
        try:
            created_dir = await asyncio.to_thread(kb_files.create_category_dir, name)
        except KbFileError as exc:
            raise ConflictError(str(exc)) from exc
        category = Category(name=name, name_key=name_key(name))
        db.add(category)
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if created_dir:
                await asyncio.to_thread(kb_files.remove_category_dir, name)
            raise ConflictError(f"已有同名分類「{name}」(名稱不分大小寫)") from exc
        except Exception:
            await db.rollback()
            if created_dir:
                await asyncio.to_thread(kb_files.remove_category_dir, name)
            raise
        await db.refresh(category)
        return category


async def rename_category(db: AsyncSession, category_id: int, raw_name: str) -> Category:
    name = _valid_name(raw_name)
    async with kb_lock():
        category = await db.get(Category, category_id)
        if category is None:
            raise NotFoundError("找不到這個分類")
        if await _name_taken(db, name_key(name), except_id=category_id):
            raise ConflictError(f"已有同名分類「{name}」(名稱不分大小寫)")
        old_name = category.name
        if old_name == name:
            return category
        try:
            await asyncio.to_thread(kb_files.rename_category_dir, old_name, name)
        except KbFileError as exc:
            raise ConflictError(str(exc)) from exc
        category.name = name
        category.name_key = name_key(name)
        try:
            await db.commit()
        except Exception:
            await db.rollback()
            await asyncio.to_thread(kb_files.rename_category_dir, name, old_name)
            raise
        return category


async def delete_category(db: AsyncSession, category_id: int) -> None:
    async with kb_lock():
        category = await db.get(Category, category_id)
        if category is None:
            raise NotFoundError("找不到這個分類")
        count = (await _item_counts(db)).get(category_id, 0)
        if count:
            raise ConflictError(f"分類「{category.name}」裡還有 {count} 筆資料,請先移到別的分類")
        if await asyncio.to_thread(graph_store.graph_exists, category.name):
            raise ConflictError(f"分類「{category.name}」有概念圖,請先到「概念圖」頁刪除概念圖")
        try:
            await asyncio.to_thread(kb_files.remove_category_dir, category.name)
        except CategoryDirNotEmptyError as exc:
            raise ConflictError(str(exc)) from exc
        except KbFileError as exc:
            raise ConflictError(str(exc)) from exc
        name = category.name
        try:
            await db.delete(category)
            await db.commit()
        except Exception:
            await db.rollback()
            await asyncio.to_thread(kb_files.create_category_dir, name)
            raise
