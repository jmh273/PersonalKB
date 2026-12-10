from fastapi import APIRouter

from app.routers import categories, imports, items

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(imports.router)
api_router.include_router(items.router)
