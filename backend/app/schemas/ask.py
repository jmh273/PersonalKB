"""問答的對外契約(design D11)。"""

from typing import Literal

from pydantic import BaseModel

from app.schemas.conversations import TurnRead


class AskRequest(BaseModel):
    question: str
    category_ids: list[int] | None = None
    conversation_id: int | None = None


class SourceRead(BaseModel):
    code: int
    item_id: int
    title: str
    category_name: str
    timed: bool
    start_ms: int | None
    end_ms: int | None
    excerpt: str
    # 文件位置(design D8):錄音的文件欄位為 null。
    kind: Literal["recording", "document"]
    doc_type: Literal["pdf", "docx", "txt", "md"] | None
    page: int | None
    heading_path: list[str] | None
    line_from: int | None
    line_to: int | None


class AskResult(BaseModel):
    status: Literal["answered", "not_found", "blocked"]
    answer: str | None
    reason: str | None
    sources: list[SourceRead]
    excluded_items: int
    cost_usd: float | None
    conversation_id: int
    turn: TurnRead
