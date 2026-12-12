"""對話的對外契約(design D6)。時間一律輸出帶時區(UTC)。"""

import json
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_serializer

from app.models import Conversation, ConversationTurn, TurnSource


class _Timed(BaseModel):
    @field_serializer("created_at", "updated_at", check_fields=False)
    def _tz(self, value: datetime) -> str:
        return _aware(value).isoformat()


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class ConversationSummary(_Timed):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    turn_count: int


class StoredSourceRead(BaseModel):
    code: int
    item_id: int | None
    title: str
    category_name: str
    timed: bool
    start_ms: int | None
    end_ms: int | None
    excerpt: str
    kind: Literal["recording", "document"]
    doc_type: Literal["pdf", "docx", "txt", "md"] | None
    page: int | None
    heading_path: list[str] | None
    line_from: int | None
    line_to: int | None
    available: bool


class TurnRead(_Timed):
    id: int
    seq: int
    question: str
    standalone_question: str | None
    rewrite_fallback: bool
    category_ids: list[int] | None
    category_names: list[str] | None
    status: Literal["answered", "not_found", "blocked"]
    answer: str | None
    reason: str | None
    sources: list[StoredSourceRead]
    excluded_items: int
    cost_usd: float | None
    created_at: datetime


class ConversationRead(_Timed):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    turns: list[TurnRead]


class ConversationUpdate(BaseModel):
    title: str


def summary_of(conversation: Conversation, turn_count: int) -> ConversationSummary:
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        turn_count=turn_count,
    )


def _source_of(row: TurnSource) -> StoredSourceRead:
    return StoredSourceRead(
        code=row.code,
        item_id=row.item_id,
        title=row.title,
        category_name=row.category_name,
        timed=row.timed,
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        excerpt=row.excerpt,
        kind="document" if row.kind == "document" else "recording",
        doc_type=row.doc_type,  # type: ignore[arg-type]
        page=row.page,
        heading_path=None if row.heading_path is None else [str(p) for p in json.loads(row.heading_path)],
        line_from=row.line_from,
        line_to=row.line_to,
        available=row.item_id is not None,
    )


def turn_of(turn: ConversationTurn) -> TurnRead:
    return TurnRead(
        id=turn.id,
        seq=turn.seq,
        question=turn.question,
        standalone_question=turn.standalone_question,
        rewrite_fallback=turn.rewrite_fallback,
        category_ids=None if turn.category_ids is None else [int(i) for i in json.loads(turn.category_ids)],
        category_names=(
            None if turn.category_names is None else [str(n) for n in json.loads(turn.category_names)]
        ),
        status=turn.status,  # type: ignore[arg-type]
        answer=turn.answer,
        reason=turn.reason,
        sources=[_source_of(s) for s in turn.sources],
        excluded_items=turn.excluded_items,
        cost_usd=turn.cost_usd,
        created_at=turn.created_at,
    )


def conversation_of(conversation: Conversation) -> ConversationRead:
    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        turns=[turn_of(t) for t in conversation.turns],
    )
