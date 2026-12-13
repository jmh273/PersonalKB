"""概念圖端點:只做 HTTP 的事;邏輯在 app.services.graph.store(design D6)。

匯入的本體是概念圖檔的原始位元組(不走 multipart,與語音轉寫端點同理);寫入的檔案與本體逐位元組相同。
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.graph import ConceptGraphRead, GraphImportResult, GraphSummary
from app.services.graph import format as graph_format
from app.services.graph import store
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError

router = APIRouter(prefix="/categories", tags=["graph"])
graphs_router = APIRouter(prefix="/graphs", tags=["graph"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)
NOT_JSON = "概念圖檔必須是 JSON"


def _too_large() -> HTTPException:
    return HTTPException(status_code=413, detail=graph_format.TOO_LARGE_MESSAGE)


@router.get("/{category_id}/graph", response_model=ConceptGraphRead)
async def read_graph(category_id: int, db: AsyncSession = Depends(get_db)) -> ConceptGraphRead:
    try:
        return await store.read_graph(db, category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.put("/{category_id}/graph", response_model=GraphImportResult)
async def import_graph(
    category_id: int, request: Request, replace: bool = False, db: AsyncSession = Depends(get_db)
) -> GraphImportResult:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().casefold()
    if media_type != "application/json":
        raise HTTPException(status_code=415, detail=NOT_JSON)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > graph_format.MAX_GRAPH_BYTES:
        raise _too_large()  # 不讀本體
    data = await request.body()
    try:
        return await store.import_graph(db, category_id, data, replace=replace)
    except store.GraphTooLargeError as exc:
        raise _too_large() from exc
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.delete("/{category_id}/graph", status_code=204)
async def delete_graph(category_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        await store.delete_graph(db, category_id)
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return Response(status_code=204)


@graphs_router.get("/", response_model=list[GraphSummary])
async def list_graphs(db: AsyncSession = Depends(get_db)) -> list[GraphSummary]:
    try:
        return await store.list_graphs(db)
    except _HANDLED as exc:
        raise to_http(exc) from exc
