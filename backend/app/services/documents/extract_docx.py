"""docx 文字抽取(design D5):位元組 → `ExtractedDoc`,純函式。

`Document.iter_inner_content()` 在 python-docx 1.2.0 存在(docx/document.py),依本體順序給段落與表格。
每個段落一行(段內換行換成空白、空段落保留成空行);表格每列一行,各格以 ` | ` 連接。
"""

import io
import re

from docx import Document
from docx.oxml.text.parfmt import CT_PPr
from docx.table import Table, _Row
from docx.text.paragraph import Paragraph

from app.services.documents.model import ExtractedDoc, ExtractError, Line

REASON_UNREADABLE = "無法讀取這份 .docx(檔案損毀,或是舊版 .doc 格式)"
REASON_NO_TEXT = "這份文件沒有文字"

# 內建樣式名稱:英文 `Heading N`;中文版 Word 可能存成 `標題 N`。N 為 1～9。
_HEADING_NAME = re.compile(r"^(?:heading|標題)\s*([1-9])$", re.IGNORECASE)


def _outline_level(p_pr: CT_PPr | None) -> int | None:
    """`w:outlineLvl` 的值 0～8 → 第 1～9 層;9(內文)或沒有 → None。"""
    if p_pr is None or p_pr.outlineLvl is None:
        return None
    value = p_pr.outlineLvl.val
    return value + 1 if 0 <= value <= 8 else None


def _heading_level(paragraph: Paragraph) -> int | None:
    style = paragraph.style
    if style is not None and style.name:
        matched = _HEADING_NAME.match(style.name.strip())
        if matched:
            return int(matched.group(1))
    direct = _outline_level(paragraph._p.pPr)
    if direct is not None:
        return direct
    if style is not None:
        return _outline_level(style.element.pPr)
    return None


def _flat(text: str) -> str:
    return " ".join(text.split("\n"))


def _row_texts(row: _Row) -> list[str]:
    """同一列的各格文字;橫向合併的儲存格在 `row.cells` 會重複出現,以底層 `_tc` 物件身分只取一次。"""
    seen: set[int] = set()
    texts: list[str] = []
    for cell in row.cells:
        if id(cell._tc) in seen:
            continue
        seen.add(id(cell._tc))
        texts.append(_flat(cell.text).strip())
    return texts


def extract_docx(data: bytes) -> ExtractedDoc:
    try:
        document = Document(io.BytesIO(data))
        lines: list[Line] = []
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                lines.append(Line(len(lines) + 1, _flat(block.text), None, _heading_level(block)))
            elif isinstance(block, Table):
                for row in block.rows:
                    lines.append(Line(len(lines) + 1, " | ".join(_row_texts(row))))
    except Exception as exc:  # noqa: BLE001 - 解析不受信任的檔案:任何失敗都是「無法讀取」
        raise ExtractError(REASON_UNREADABLE) from exc
    if not any(line.text.strip() for line in lines):
        raise ExtractError(REASON_NO_TEXT)
    return ExtractedDoc("docx", lines)
