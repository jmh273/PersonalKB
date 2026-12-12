"""對話與每一輪的讀寫(design D1、D5)。不碰 HTTP、不呼叫 Gemini。

時間以 UTC(不帶時區)寫入資料庫;API 輸出時由 schema 補上時區。
`NotFoundError` 與 `InvalidInputError` 沿用 library 的例外類別,由 router 對應成 HTTP 狀態。
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Conversation, ConversationTurn, TurnSource
from app.services.library.errors import InvalidInputError, NotFoundError

TITLE_CHARS = 30
TITLE_MAX_CHARS = 100
NOT_FOUND_MESSAGE = "找不到這段對話"


@dataclass(frozen=True)
class SourceData:
    """一筆出處快照(欄位同提問當時的 Source)。"""

    code: int
    item_id: int | None
    title: str
    category_name: str
    kind: str
    doc_type: str | None
    timed: bool
    start_ms: int | None
    end_ms: int | None
    page: int | None
    heading_path: list[str] | None
    line_from: int | None
    line_to: int | None
    excerpt: str


@dataclass(frozen=True)
class TurnData:
    question: str
    standalone_question: str | None
    rewrite_fallback: bool
    category_ids: list[int] | None
    category_names: list[str] | None
    status: str
    answer: str | None
    reason: str | None
    excluded_items: int
    cost_usd: float | None
    sources: Sequence[SourceData] = field(default_factory=list)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def default_title(question: str) -> str:
    flat = re.sub(r"\s+", " ", question).strip()
    return flat if len(flat) <= TITLE_CHARS else flat[:TITLE_CHARS] + "…"


def validate_title(title: str) -> str:
    stripped = title.strip()
    if not stripped:
        raise InvalidInputError("標題不可為空")
    if len(stripped) > TITLE_MAX_CHARS:
        raise InvalidInputError("標題最多 100 字")
    return stripped


async def list_conversations(db: AsyncSession, q: str | None = None) -> list[tuple[Conversation, int]]:
    """清單:依 updated_at 新到舊、同時間 id 大者在前;回 (對話, 輪數)。"""
    count = (
        select(func.count(ConversationTurn.id))
        .where(ConversationTurn.conversation_id == Conversation.id)
        .scalar_subquery()
    )
    stmt = select(Conversation, count).order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    keyword = (q or "").strip()
    if keyword:
        stmt = stmt.where(
            or_(
                Conversation.title.contains(keyword, autoescape=True),
                exists().where(
                    ConversationTurn.conversation_id == Conversation.id,
                    or_(
                        ConversationTurn.question.contains(keyword, autoescape=True),
                        ConversationTurn.standalone_question.contains(keyword, autoescape=True),
                        ConversationTurn.answer.contains(keyword, autoescape=True),
                    ),
                ),
            )
        )
    return [(conv, int(n)) for conv, n in (await db.execute(stmt)).all()]


async def get_conversation(db: AsyncSession, conversation_id: int) -> Conversation:
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(selectinload(Conversation.turns).selectinload(ConversationTurn.sources))
    )
    conversation = (await db.execute(stmt)).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError(NOT_FOUND_MESSAGE)
    return conversation


async def turn_count(db: AsyncSession, conversation_id: int) -> int:
    stmt = select(func.count(ConversationTurn.id)).where(
        ConversationTurn.conversation_id == conversation_id
    )
    return int((await db.execute(stmt)).scalar_one())


async def retitle(db: AsyncSession, conversation_id: int, title: str) -> Conversation:
    """改標題不改 updated_at(清單順序只隨新的一輪變動)。"""
    conversation = await get_conversation(db, conversation_id)
    conversation.title = validate_title(title)
    await db.commit()
    return conversation


async def delete_conversation(db: AsyncSession, conversation_id: int) -> None:
    await get_conversation(db, conversation_id)
    # 以 SQL 刪除讓資料庫的 ON DELETE CASCADE 串接刪除每一輪與出處。
    await db.execute(delete(Conversation).where(Conversation.id == conversation_id))
    await db.commit()


async def recent_history(db: AsyncSession, conversation_id: int, n: int) -> list[ConversationTurn]:
    """最近 n 輪(依 seq 由舊到新);對話不存在丟 NotFoundError。"""
    await _require(db, conversation_id)
    stmt = (
        select(ConversationTurn)
        .where(ConversationTurn.conversation_id == conversation_id)
        .order_by(ConversationTurn.seq.desc())
        .limit(n)
    )
    return list(reversed(list((await db.execute(stmt)).scalars())))


async def _require(db: AsyncSession, conversation_id: int) -> None:
    found = (
        await db.execute(select(Conversation.id).where(Conversation.id == conversation_id))
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError(NOT_FOUND_MESSAGE)


async def append_turn(
    db: AsyncSession,
    conversation_id: int | None,
    data: TurnData,
    now: datetime | None = None,
) -> tuple[Conversation, ConversationTurn]:
    """新增一輪;conversation_id 為 None 時先建對話(同一個交易)。更新對話的 updated_at。"""
    stamp = now or utcnow()
    if conversation_id is None:
        conversation = Conversation(
            title=default_title(data.question), created_at=stamp, updated_at=stamp
        )
        db.add(conversation)
        await db.flush()
        seq = 1
    else:
        await _require(db, conversation_id)
        conversation = (
            await db.execute(select(Conversation).where(Conversation.id == conversation_id))
        ).scalar_one()
        top = (
            await db.execute(
                select(func.max(ConversationTurn.seq)).where(
                    ConversationTurn.conversation_id == conversation_id
                )
            )
        ).scalar_one()
        seq = (top or 0) + 1
        conversation.updated_at = stamp
    turn = ConversationTurn(
        conversation_id=conversation.id,
        seq=seq,
        question=data.question,
        standalone_question=data.standalone_question,
        rewrite_fallback=data.rewrite_fallback,
        category_ids=None if data.category_ids is None else json.dumps(data.category_ids),
        category_names=(
            None
            if data.category_names is None
            else json.dumps(data.category_names, ensure_ascii=False)
        ),
        status=data.status,
        answer=data.answer,
        reason=data.reason,
        excluded_items=data.excluded_items,
        cost_usd=data.cost_usd,
        created_at=stamp,
    )
    turn.sources = [
        TurnSource(
            position=position,
            code=s.code,
            item_id=s.item_id,
            title=s.title,
            category_name=s.category_name,
            kind=s.kind,
            doc_type=s.doc_type,
            timed=s.timed,
            start_ms=s.start_ms,
            end_ms=s.end_ms,
            page=s.page,
            heading_path=None if s.heading_path is None else json.dumps(s.heading_path, ensure_ascii=False),
            line_from=s.line_from,
            line_to=s.line_to,
            excerpt=s.excerpt,
        )
        for position, s in enumerate(data.sources, start=1)
    ]
    db.add(turn)
    await db.commit()
    return conversation, turn
