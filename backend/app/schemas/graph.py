"""概念圖的對外契約(design D6)。欄位與前端 services/graph.ts 是同一份契約的兩側;`aliases` 不回傳。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GraphRef(BaseModel):
    source: str
    line_from: int
    line_to: int
    anchor_line: int | None
    start_ms: int | None


class GraphConceptRead(BaseModel):
    id: str
    label: str
    topic: str | None
    note: str | None
    refs: list[GraphRef]


class GraphRelationRead(BaseModel):
    # `from` 是 Python 關鍵字:欄位名 from_,序列化與接收都用別名 "from"。
    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    type: str
    confidence: Literal["extracted", "inferred", "ambiguous"]
    refs: list[GraphRef]


class GraphGroupRead(BaseModel):
    id: str
    label: str
    concepts: list[str]


class GraphSource(BaseModel):
    id: str
    file: str
    item_id: int | None
    item_title: str | None
    kind: Literal["recording", "document"] | None
    doc_type: Literal["pdf", "docx", "txt", "md"] | None
    timed: bool
    stale: bool


class GraphUnmatched(BaseModel):
    concepts: int
    relations: int
    files: list[str]


class ConceptGraphRead(BaseModel):
    category_id: int
    title: str | None
    concepts: list[GraphConceptRead]
    relations: list[GraphRelationRead]
    groups: list[GraphGroupRead]
    sources: list[GraphSource]
    unmatched: GraphUnmatched


class GraphImportResult(BaseModel):
    concepts: int
    relations: int
    groups: int
    unmatched: GraphUnmatched


class GraphSummary(BaseModel):
    """概念圖列表的一筆(concept-graph-section D3)。`status="error"` 時 title 與三個數都是 None。"""

    category_id: int
    category_name: str
    status: Literal["ok", "error"]
    error: str | None
    title: str | None
    concepts: int | None
    relations: int | None
    groups: int | None
    updated_at: str | None
