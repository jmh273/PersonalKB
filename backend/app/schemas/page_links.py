"""頁次連結的對外契約(page-links D8)。欄位與前端 services/pageLinks.ts 是同一份契約的兩側。"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

CheckReason = Literal["corrected", "cue_changed", "cue_missing", "doc_changed"]
ItemId = Annotated[int, Field(ge=1, lt=2**63)]


class LinkedDocument(BaseModel):
    document_id: int
    title: str
    page_count: int
    offset: int | None  # None = 未知
    offset_manual: bool
    offset_check: bool  # 更新 PDF 後手動位移待確認
    recognizing: bool  # 只在真的排隊或辨識中
    other_recordings: int
    image_versions: list[str]  # 一頁一個,給頁面圖的 v


class PageRange(BaseModel):
    id: int
    document_id: int
    from_ms: int
    check_reason: CheckReason | None


class PageMarkRead(BaseModel):
    id: int
    origin: Literal["auto", "manual"]
    start_ms: int
    cue_index: int | None  # None = 找不到句子
    cue_text: str
    document_id: int  # 算好的那一份
    document_chosen: bool
    pdf_page: int
    printed_page: int  # 可能小於 1
    page_chosen: bool
    out_of_range: bool
    check_reason: CheckReason | None


class PageLinksRead(BaseModel):
    documents: list[LinkedDocument]  # 第一份是主講義
    ranges: list[PageRange]
    marks: list[PageMarkRead]  # 播放順序


class DocumentIds(BaseModel):
    document_ids: list[ItemId] = Field(min_length=1)


class RangeCreate(BaseModel):
    cue_index: int
    start_ms: int
    document_id: ItemId


class MarkCreate(RangeCreate):
    pdf_page: int


class MarkPatch(BaseModel):
    pdf_page: int | None = None
    document_id: ItemId | None = None
    confirmed: bool = False


class RangePatch(BaseModel):
    confirmed: bool = False


class OffsetSave(BaseModel):
    offset: int | None  # None = 回到自動


class LinkedRecordings(BaseModel):
    count: int
