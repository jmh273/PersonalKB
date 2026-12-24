"""文件匯入與檢視的對外契約(design D10)。欄位與前端 services/documents.ts 是同一份契約的兩側。"""

from typing import Literal

from pydantic import BaseModel

DocTypeName = Literal["pdf", "docx", "txt", "md"]


class DocScanRequest(BaseModel):
    paths: list[str]


class DocSourceFile(BaseModel):
    name: str
    doc_type: DocTypeName
    status: Literal["new", "imported", "source_updated", "unavailable"]
    reason: str | None
    item_id: int | None


class DocScanResponse(BaseModel):
    source_dir: str
    preselect: list[str]
    files: list[DocSourceFile]


class DocImportRequest(BaseModel):
    source_dir: str
    names: list[str]
    category_id: int


class RecognitionNeed(BaseModel):
    """有待辨識的頁而元件不能用;`component`、`action` 與 ComponentRead 的 `state`、`action` 同值。"""

    pages: list[int]
    whole: bool  # 每一頁都待辨識
    component: Literal["not_installed", "incompatible", "broken", "unsupported"]
    action: Literal["install", "update"] | None


class DocImportResult(BaseModel):
    name: str
    item_id: int | None
    title: str | None
    error: str | None
    warning: str | None
    needs_recognition: RecognitionNeed | None


class DocLine(BaseModel):
    no: int
    text: str
    page: int | None
    heading_level: int | None


class DocPageNote(BaseModel):
    """需要說明的頁;`reason` 只放原因,不帶「辨識失敗:」。"""

    page: int  # PDF 頁碼
    state: Literal["pending", "failed", "no_text"]
    reason: str | None


class DocumentRead(BaseModel):
    doc_type: DocTypeName
    title: str
    lines: list[DocLine]
    # 非 PDF 為空清單與 null
    pages: list[DocPageNote] = []
    page_count: int | None = None
