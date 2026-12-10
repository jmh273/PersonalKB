"""txt / md 文字抽取(design D5):解碼沿用錄音 TXT 的解碼器;行號等於原檔行號(含空行)。

md 標題只認 ATX:行首 1～6 個 `#` 後接空白或行尾;在 ``` 或 `~~~` 圍住的程式碼區塊內的不算。
Setext(底線式)標題不認。txt 不認任何標題。
"""

import re
from typing import Literal

from app.services.documents.model import ExtractedDoc, ExtractError, Line
from app.services.library import transcripts

REASON_NO_TEXT = "這份文件沒有文字"

_ATX = re.compile(r"^(#{1,6})(?:[ \t]|$)")
_FENCE = re.compile(r"^(`{3,}|~{3,})")


def markdown_structure(texts: list[str]) -> tuple[list[int | None], list[bool]]:
    """逐行的 (標題層級, 是否在程式碼區塊內)。圍欄行本身算區塊內;區塊內的行不認標題。切段器共用同一套判定。"""
    levels: list[int | None] = []
    in_block: list[bool] = []
    fence: str | None = None  # 目前所在區塊的圍欄(字元與長度)
    for text in texts:
        opened = _FENCE.match(text)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
            levels.append(None)
            in_block.append(True)
        elif opened:
            fence = opened.group(1)
            levels.append(None)
            in_block.append(True)
        else:
            heading = _ATX.match(text)
            levels.append(len(heading.group(1)) if heading else None)
            in_block.append(False)
    return levels, in_block


def extract_text(data: bytes, doc_type: Literal["txt", "md"]) -> ExtractedDoc:
    try:
        text = transcripts.decode_text(data)
    except transcripts.TranscriptError as exc:
        raise ExtractError(str(exc)) from exc
    texts = text.splitlines()
    if not any(line.strip() for line in texts):
        raise ExtractError(REASON_NO_TEXT)
    levels = markdown_structure(texts)[0] if doc_type == "md" else [None] * len(texts)
    lines = [Line(no, line, None, level) for no, (line, level) in enumerate(zip(texts, levels, strict=True), 1)]
    return ExtractedDoc(doc_type, lines)
