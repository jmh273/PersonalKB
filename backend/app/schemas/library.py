"""知識庫的對外契約(design D11)。欄位與前端 services/api.ts 是同一份契約的兩側。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class CategoryCreate(BaseModel):
    name: str


class CategoryUpdate(BaseModel):
    name: str


class CategoryRead(BaseModel):
    id: int
    name: str
    item_count: int
    # 分類資料夾內有 .pkb-graph.json;知識庫位置無效時一律 false(design D6)。
    has_graph: bool


class ItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    category_id: int
    title: str
    # 不帶時區的本地時間;序列化成 `2026-11-30T14:05:09`,前端只切字串取日期。
    recorded_at: datetime | None
    duration_s: float | None
    timed: bool
    source_changed: bool
    # 文件的格式(由 item_files 的角色推得);錄音為 None。
    doc_type: Literal["pdf", "docx", "txt", "md"] | None
    # 使用者修正過的頁數(PDF);前端據此決定更新前要不要預先檢查
    edited_pages: int = 0


class ItemMove(BaseModel):
    category_id: int


class Cue(BaseModel):
    start_ms: int
    end_ms: int
    text: str


class TranscriptRead(BaseModel):
    cues: list[Cue] | None
    lines: list[str]


class ScanRequest(BaseModel):
    paths: list[str]


class SourceGroup(BaseModel):
    prefix: str
    status: Literal["new", "imported", "source_updated", "unavailable"]
    reason: str | None
    item_id: int | None
    has_srt: bool
    # 有潤稿 TXT(錄音匯入頁:原因「沒有 MP3」且它為真時,才提供「改用文件匯入」)。
    has_polished_txt: bool


class ScanResponse(BaseModel):
    source_dir: str
    preselect: list[str]
    groups: list[SourceGroup]


class ImportRequest(BaseModel):
    source_dir: str
    prefixes: list[str]
    category_id: int


class ImportResult(BaseModel):
    prefix: str
    item_id: int | None
    title: str | None
    error: str | None
