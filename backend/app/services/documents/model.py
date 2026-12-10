"""文件抽取的統一輸出(design D5):切段器與檢視頁吃同一份,行號才對得上。"""

from dataclasses import dataclass, field
from typing import Literal

DocType = Literal["pdf", "docx", "txt", "md"]


@dataclass(frozen=True)
class Line:
    """抽出文字的一行。`no` 全文件連續、1 起算(含空行);PDF 的 `page` 為 1 起算頁碼,其他格式為 None。"""

    no: int
    text: str
    page: int | None = None
    heading_level: int | None = None


@dataclass(frozen=True)
class ExtractedDoc:
    doc_type: DocType
    lines: list[Line]
    # 不影響是否匯入的提醒(例如 PDF 部分頁沒有文字);空 = 沒有。
    warnings: list[str] = field(default_factory=list)


class ExtractError(Exception):
    """抽不出文字;`reason` 是給使用者看的原因。"""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)
