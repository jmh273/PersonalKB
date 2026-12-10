"""索引的對外契約(design D11)。"""

from typing import Literal

from pydantic import BaseModel, Field


class IndexGlobalRead(BaseModel):
    state: Literal["ok", "missing", "stale", "model_changed"]
    reason: str | None


class IndexJobRead(BaseModel):
    running: bool
    done: int
    total: int


class IndexItemRead(BaseModel):
    item_id: int
    state: Literal["queued", "running", "failed", "stale"]
    reason: str | None


class IndexStatusRead(BaseModel):
    # `global` 是 Python 關鍵字,欄位以別名輸出。
    global_: IndexGlobalRead = Field(serialization_alias="global")
    job: IndexJobRead
    items: list[IndexItemRead]


class EstimateRead(BaseModel):
    segments: int
    chars: int
    tokens: int
    model: str
    cost_usd: float | None
