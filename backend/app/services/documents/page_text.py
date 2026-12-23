"""辨識出的文字框 → 依閱讀順序排好的行(pdf-ocr D10):純函式。

只用在辨識結果;文字層與使用者修正過的文字不經過這裡。
🔴 分欄與分列的門檻未以真實資料量測;保守的一邊是不分欄(任一條件不成立就當單欄)。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from app.services.documents.glyph_variants import VARIANTS
from app.services.ocr.protocol import OcrBox

RULES_VERSION = "layout/1"  # 併入 doc_pages.engine 供追查;改版不自動重做已存的頁
MIN_SCORE = 0.5  # 元件本身不過濾
COLUMN_GAP_HEIGHTS = 2  # 欄間空白至少幾倍中位字高
COLUMN_MIN_BOXES = 5
COLUMN_MIN_PERCENT = 30  # 每一欄至少占內容區寬度
LINE_MIN_PERCENT = 60  # 多數框至少這麼寬(相對於該欄):整段內文的樣子
ROW_TOLERANCE = 0.5  # 垂直中心差小於幾倍中位字高算同一列
MAX_SPLIT_DEPTH = 2  # 分一次,每欄最多再分一次

_TABLE = str.maketrans(VARIANTS)


@dataclass(frozen=True)
class _Box:
    text: str
    left: float
    right: float
    top: float
    bottom: float


def _rect(box: OcrBox) -> _Box:
    xs, ys = [x for x, _ in box.points], [y for _, y in box.points]
    return _Box(box.text.strip(), min(xs), max(xs), min(ys), max(ys))


def _width(boxes: Sequence[_Box]) -> float:
    return max(b.right for b in boxes) - min(b.left for b in boxes)


def _is_column(side: Sequence[_Box], content_width: float) -> bool:
    if len(side) < COLUMN_MIN_BOXES:
        return False
    width = _width(side)
    long_lines = sum((b.right - b.left) * 100 >= LINE_MIN_PERCENT * width for b in side)
    return width * 100 >= COLUMN_MIN_PERCENT * content_width and long_lines * 2 > len(side)


def _gaps(boxes: Sequence[_Box]) -> list[tuple[float, float]]:
    """沒有任何框跨過的垂直空白:(寬度, 右緣)。"""
    found: list[tuple[float, float]] = []
    reach: float | None = None
    for box in sorted(boxes, key=lambda b: b.left):
        if reach is not None and box.left > reach:
            found.append((box.left - reach, box.left))
        reach = box.right if reach is None else max(reach, box.right)
    return found


def _split(boxes: list[_Box], height: float) -> tuple[list[_Box], list[_Box]] | None:
    for gap, edge in sorted(_gaps(boxes), reverse=True):
        if gap < COLUMN_GAP_HEIGHTS * height:
            break
        left = [b for b in boxes if b.left < edge]
        right = [b for b in boxes if b.left >= edge]
        content = _width(boxes)
        if _is_column(left, content) and _is_column(right, content):
            return left, right
    return None


def _rows(boxes: Sequence[_Box], height: float) -> list[str]:
    rows: list[list[_Box]] = []
    anchor = 0.0
    for box in sorted(boxes, key=lambda b: b.top + b.bottom):
        center = (box.top + box.bottom) / 2
        if rows and center - anchor < ROW_TOLERANCE * height:
            rows[-1].append(box)
        else:
            rows.append([box])
            anchor = center
    return ["  ".join(b.text for b in sorted(row, key=lambda b: b.left)) for row in rows]


def _ordered(boxes: list[_Box], height: float, depth: int) -> list[str]:
    columns = _split(boxes, height) if depth < MAX_SPLIT_DEPTH else None
    if columns is None:
        return _rows(boxes, height)
    return [line for column in columns for line in _ordered(column, height, depth + 1)]


def text_lines(boxes: Sequence[OcrBox]) -> list[str]:
    """丟掉低信心與空白的框 → 分欄 → 分列 → 換掉已知的異體字。"""
    kept = [_rect(b) for b in boxes if b.score >= MIN_SCORE and b.text.strip()]
    if not kept:
        return []
    height = median(b.bottom - b.top for b in kept)
    return [line.translate(_TABLE) for line in _ordered(kept, height, 0)]
