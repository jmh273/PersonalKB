"""分類端點:只做 HTTP 的事;邏輯在 app.services.library.categories。"""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.library import CategoryCreate, CategoryRead, CategoryUpdate
from app.services.graph import store as graph_store
from app.services.index import jobs
from app.services.library import categories as service
from app.services.library import items as items_service
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(prefix="/categories", tags=["categories"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


@router.get("/", response_model=list[CategoryRead])
async def list_categories(db: AsyncSession = Depends(get_db)) -> list[CategoryRead]:
    rows = await service.list_categories(db)
    flags = await graph_store.categories_have_graph([c.name for c, _ in rows])
    return [
        CategoryRead(id=c.id, name=c.name, item_count=count, has_graph=has_graph)
        for (c, count), has_graph in zip(rows, flags, strict=True)
    ]


@router.post("/", response_model=CategoryRead, status_code=201)
async def create_category(payload: CategoryCreate, db: AsyncSession = Depends(get_db)) -> CategoryRead:
    try:
        category = await service.create_category(db, payload.name)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    (has_graph,) = await graph_store.categories_have_graph([category.name])
    return CategoryRead(id=category.id, name=category.name, item_count=0, has_graph=has_graph)


@router.get("/{category_id}", response_model=CategoryRead)
async def read_category(category_id: int, db: AsyncSession = Depends(get_db)) -> CategoryRead:
    try:
        category, count = await service.get_category(db, category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    (has_graph,) = await graph_store.categories_have_graph([category.name])
    return CategoryRead(id=category.id, name=category.name, item_count=count, has_graph=has_graph)


@router.patch("/{category_id}", response_model=CategoryRead)
async def rename_category(
    category_id: int, payload: CategoryUpdate, db: AsyncSession = Depends(get_db)
) -> CategoryRead:
    try:
        category = await service.rename_category(db, category_id, payload.name)
        _, count = await service.get_category(db, category_id)
        renamed_items = await items_service.list_items(db, category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    jobs.kick([item.id for item in renamed_items])  # 嵌入文字的前綴帶分類名,改名後該分類全部項目要補算
    (has_graph,) = await graph_store.categories_have_graph([category.name])
    return CategoryRead(id=category.id, name=category.name, item_count=count, has_graph=has_graph)


@router.delete("/{category_id}", status_code=204)
async def delete_category(category_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        await service.delete_category(db, category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)
