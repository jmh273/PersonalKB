"""設定與用量的對外契約(design D11)。欄位與前端 services 是同一份契約的兩側。"""

from typing import Literal

from pydantic import BaseModel


class KeyRead(BaseModel):
    state: Literal["unset", "set", "unreadable"]
    last4: str | None


class PriceRowRead(BaseModel):
    model: str
    input: float | None
    output: float | None
    checked_on: str
    stale: bool


class KbDirRead(BaseModel):
    path: str
    source: Literal["default", "env", "ui"]
    item_count: int


class SettingsRead(BaseModel):
    key: KeyRead
    text_model: str
    embedding_model: str
    prices: list[PriceRowRead]
    kb_dir: KbDirRead


class PriceRowWrite(BaseModel):
    model: str
    input: float | None = None
    output: float | None = None
    checked_on: str


class SettingsPatch(BaseModel):
    text_model: str | None = None
    embedding_model: str | None = None
    prices: list[PriceRowWrite] | None = None


class KeyWrite(BaseModel):
    key: str


class KbDirWrite(BaseModel):
    path: str


class UsageGroupRead(BaseModel):
    key: str
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    cost_usd: float | None
    unknown_cost_calls: int


class UsageRead(BaseModel):
    by_purpose: list[UsageGroupRead]
    by_model: list[UsageGroupRead]
    total: UsageGroupRead
