"""對話端點:只做 HTTP 的事;邏輯在 app.services.qa.conversations。"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.conversations import (
    ConversationRead,
    ConversationSummary,
    ConversationUpdate,
    conversation_of,
    summary_of,
)
from app.services.library.errors import InvalidInputError, NotFoundError
from app.services.qa import conversations as service

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _not_found(exc: NotFoundError) -> HTTPException:
    return HTTPException(status_code=404, detail=exc.message)


@router.get("/", response_model=list[ConversationSummary])
async def list_conversations(
    q: str | None = None, db: AsyncSession = Depends(get_db)
) -> list[ConversationSummary]:
    return [summary_of(c, n) for c, n in await service.list_conversations(db, q)]


@router.get("/{conversation_id}", response_model=ConversationRead)
async def read_conversation(
    conversation_id: int, db: AsyncSession = Depends(get_db)
) -> ConversationRead:
    try:
        return conversation_of(await service.get_conversation(db, conversation_id))
    except NotFoundError as exc:
        raise _not_found(exc) from exc


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    conversation_id: int, payload: ConversationUpdate, db: AsyncSession = Depends(get_db)
) -> ConversationSummary:
    try:
        conversation = await service.retitle(db, conversation_id, payload.title)
        count = await service.turn_count(db, conversation_id)
    except NotFoundError as exc:
        raise _not_found(exc) from exc
    except InvalidInputError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    return summary_of(conversation, count)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        await service.delete_conversation(db, conversation_id)
    except NotFoundError as exc:
        raise _not_found(exc) from exc
    return Response(status_code=204)
