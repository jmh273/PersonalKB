from fastapi import APIRouter

from app.routers import (
    ask,
    categories,
    components,
    conversations,
    documents,
    graph,
    imports,
    index,
    items,
    page_links,
    recognition,
    settings,
    source_picker,
    speech,
    usage,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(components.router)
api_router.include_router(graph.router)
api_router.include_router(graph.graphs_router)
api_router.include_router(imports.router)
api_router.include_router(documents.router)
api_router.include_router(items.router)
api_router.include_router(recognition.router)
api_router.include_router(page_links.router)
api_router.include_router(settings.router)
api_router.include_router(source_picker.router)
api_router.include_router(usage.router)
api_router.include_router(index.router)
api_router.include_router(ask.router)
api_router.include_router(conversations.router)
api_router.include_router(speech.router)
