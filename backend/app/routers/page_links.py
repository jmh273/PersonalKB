"""頁次連結端點:只做 HTTP 的事;邏輯在 app.services.page_links。"""

from collections.abc import Awaitable
from typing import TypeVar

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers._errors import to_http
from app.schemas.page_links import (
    DocumentIds,
    LinkedRecordings,
    MarkCreate,
    MarkPatch,
    OffsetSave,
    PageLinksRead,
    RangeCreate,
    RangePatch,
)
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError
from app.services.page_links import service

router = APIRouter(prefix="/items", tags=["page-links"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)
_T = TypeVar("_T")


async def _answer(work: Awaitable[_T]) -> _T:
    try:
        return await work
    except _HANDLED as exc:
        raise to_http(exc) from exc


@router.get("/{recording_id}/page-links", response_model=PageLinksRead)
async def read(recording_id: int, db: AsyncSession = Depends(get_db)) -> PageLinksRead:
    return await _answer(service.read(db, recording_id))


@router.post("/{recording_id}/page-links/documents", response_model=PageLinksRead)
async def add_documents(
    recording_id: int, payload: DocumentIds, db: AsyncSession = Depends(get_db)
) -> PageLinksRead:
    return await _answer(service.add_documents(db, recording_id, payload.document_ids))


@router.put("/{recording_id}/page-links/documents", response_model=PageLinksRead)
async def reorder(recording_id: int, payload: DocumentIds, db: AsyncSession = Depends(get_db)) -> PageLinksRead:
    return await _answer(service.reorder(db, recording_id, payload.document_ids))


@router.delete("/{recording_id}/page-links/documents/{document_id}", response_model=PageLinksRead)
async def remove_document(
    recording_id: int, document_id: int, db: AsyncSession = Depends(get_db)
) -> PageLinksRead:
    return await _answer(service.remove_document(db, recording_id, document_id))


@router.post("/{recording_id}/page-links/marks", response_model=PageLinksRead)
async def add_mark(recording_id: int, payload: MarkCreate, db: AsyncSession = Depends(get_db)) -> PageLinksRead:
    return await _answer(
        service.add_mark(
            db, recording_id, payload.cue_index, payload.start_ms, payload.document_id, payload.pdf_page
        )
    )


@router.patch("/{recording_id}/page-links/marks/{mark_id}", response_model=PageLinksRead)
async def patch_mark(
    recording_id: int, mark_id: int, payload: MarkPatch, db: AsyncSession = Depends(get_db)
) -> PageLinksRead:
    return await _answer(
        service.patch_mark(db, recording_id, mark_id, payload.pdf_page, payload.document_id, payload.confirmed)
    )


@router.delete("/{recording_id}/page-links/marks/{mark_id}", response_model=PageLinksRead)
async def delete_mark(recording_id: int, mark_id: int, db: AsyncSession = Depends(get_db)) -> PageLinksRead:
    return await _answer(service.delete_mark(db, recording_id, mark_id))


@router.post("/{recording_id}/page-links/ranges", response_model=PageLinksRead)
async def add_range(
    recording_id: int, payload: RangeCreate, db: AsyncSession = Depends(get_db)
) -> PageLinksRead:
    return await _answer(
        service.add_range(db, recording_id, payload.cue_index, payload.start_ms, payload.document_id)
    )


@router.patch("/{recording_id}/page-links/ranges/{range_id}", response_model=PageLinksRead)
async def patch_range(
    recording_id: int, range_id: int, payload: RangePatch, db: AsyncSession = Depends(get_db)
) -> PageLinksRead:
    return await _answer(service.patch_range(db, recording_id, range_id, payload.confirmed))


@router.delete("/{recording_id}/page-links/ranges/{range_id}", response_model=PageLinksRead)
async def delete_range(recording_id: int, range_id: int, db: AsyncSession = Depends(get_db)) -> PageLinksRead:
    return await _answer(service.delete_range(db, recording_id, range_id))


@router.put("/{item_id}/page-offset", status_code=204)
async def set_offset(item_id: int, payload: OffsetSave, db: AsyncSession = Depends(get_db)) -> Response:
    await _answer(service.set_offset(db, item_id, payload.offset))
    return Response(status_code=204)


@router.get("/{item_id}/linked-recordings", response_model=LinkedRecordings)
async def linked_recordings(item_id: int, db: AsyncSession = Depends(get_db)) -> LinkedRecordings:
    return LinkedRecordings(count=await _answer(service.linked_count(db, item_id)))
