"""問答的對外契約(design D11)。"""

from typing import Literal

from pydantic import BaseModel


class AskRequest(BaseModel):
    question: str
    category_ids: list[int] | None = None


class SourceRead(BaseModel):
    code: int
    item_id: int
    title: str
    category_name: str
    timed: bool
    start_ms: int | None
    end_ms: int | None
    excerpt: str


class AskResult(BaseModel):
    status: Literal["answered", "not_found", "blocked"]
    answer: str | None
    reason: str | None
    sources: list[SourceRead]
    excluded_items: int
    cost_usd: float | None
