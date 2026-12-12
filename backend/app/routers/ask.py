"""問答端點:只做 HTTP 的事;邏輯在 app.services.qa.ask。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.llm.deps import get_gateway
from app.llm.errors import HTTP_STATUS, LlmError
from app.llm.gateway import LlmGateway
from app.routers._errors import to_http
from app.schemas.ask import AskRequest, AskResult, SourceRead
from app.schemas.conversations import turn_of
from app.services.library.errors import LibraryError
from app.services.library.kb_files import KbFileError
from app.services.library.kb_location import KbLocationError
from app.services.qa import ask as service

router = APIRouter(prefix="/ask", tags=["ask"])

_HANDLED = (LibraryError, KbFileError, KbLocationError)


@router.post("/", response_model=AskResult)
async def ask(
    payload: AskRequest,
    db: AsyncSession = Depends(get_db),
    gateway: LlmGateway = Depends(get_gateway),
) -> AskResult:
    try:
        outcome = await service.ask(
            db, gateway, payload.question, payload.category_ids, payload.conversation_id
        )
    except service.AskUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LlmError as exc:
        raise HTTPException(status_code=HTTP_STATUS[exc.code], detail=exc.message) from exc
    except _HANDLED as exc:
        raise to_http(exc) from exc
    return AskResult(
        status=outcome.status,
        answer=outcome.answer,
        reason=outcome.reason,
        sources=[SourceRead(**vars(s)) for s in outcome.sources],
        excluded_items=outcome.excluded_items,
        cost_usd=outcome.cost_usd,
        conversation_id=outcome.conversation_id,
        turn=turn_of(outcome.turn),
    )
