"""PDF 辨識的對外契約(pdf-ocr D7、D8)。欄位與前端 services/recognition.ts 是同一份契約的兩側。"""

from typing import Literal

from pydantic import BaseModel

RecognitionStateName = Literal["waiting", "queued", "running", "failed", "stopped"]
PageStateName = Literal["ok", "pending", "failed", "no_text", "blank"]


class RecognitionItem(BaseModel):
    item_id: int
    state: RecognitionStateName
    done: int
    total: int
    reason: str | None  # 完整可顯示的文字
    needs_component: bool


class RecognitionStatus(BaseModel):
    component_ready: bool
    items: list[RecognitionItem]  # 只列有話要說的項目


class PageRead(BaseModel):
    page: int  # PDF 頁碼
    page_count: int
    state: PageStateName
    text: str
    edited: bool
    rotation: int
    image_version: str
    reason: str | None  # 只放原因,不帶「辨識失敗:」


class PageSave(BaseModel):
    text: str


class RotationSave(BaseModel):
    rotation: Literal[0, 90, 180, 270]


class PageRecognize(BaseModel):
    overwrite_edited: bool = False


class DocumentRecognize(BaseModel):
    scope: Literal["all", "failed"]


class UpdateRequest(BaseModel):
    lost_edited_pages: list[int] = []  # 使用者確認過會失去修正的舊 PDF 頁碼


class UpdatePreview(BaseModel):
    lost_edited_pages: list[int]
