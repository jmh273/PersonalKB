"""印刷頁碼與位移(pdf-ocr D11):純函式。

PDF 頁碼(`pdf_page`,1 起)與頁面上印的頁碼(`printed_page`)是兩回事;位移 `offset` = pdf_page − printed_page,
換算只有 `to_pdf_page` 一處。位移未知是 None,不是 0。
座標一律原點在左上、y 向下;角度是在 PDF 自帶旋轉之上再順時針轉的度數。
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence

from app.services.ocr.protocol import OcrBox

MIN_SCORE = 0.5
FOOTER_TOP = 0.95  # 框中心要在頁高的這個比例以下(放寬到 0.90 會抓到內文編號)
MIN_VOTES = 3  # 保守選擇,未受考驗
MIN_SHARE_PERCENT = 60

_PAGE_NUMBER = re.compile(r"[0-9]{1,3}")

PageNumber = tuple[int, OcrBox, int]  # (印刷頁碼, 那一個框, 框所在的角度)


def parse_page_number(text: str) -> int | None:
    """整行(NFKC 後)是一到三位數才算。"""
    normalized = unicodedata.normalize("NFKC", text).strip()
    return int(normalized) if _PAGE_NUMBER.fullmatch(normalized) else None


def is_footer(center_y: float, page_height: float) -> bool:
    return center_y >= FOOTER_TOP * page_height


def _center(box: OcrBox) -> tuple[float, float]:
    xs, ys = [x for x, _ in box.points], [y for _, y in box.points]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def find_page_number(boxes: Sequence[OcrBox], page_height: float) -> tuple[int, OcrBox] | None:
    """一張圖的辨識結果裡,頁尾那個單獨的數字;多筆取最下面一筆。"""
    found: list[tuple[float, int, OcrBox]] = []
    for box in boxes:
        number = parse_page_number(box.text)
        center_y = _center(box)[1]
        if number is not None and box.score >= MIN_SCORE and is_footer(center_y, page_height):
            found.append((center_y, number, box))
    if not found:
        return None
    _, number, box = max(found, key=lambda entry: entry[0])
    return number, box


def choose_page_number(
    upright: Sequence[OcrBox],
    body: Sequence[OcrBox],
    body_rotation: int,
    *,
    rotation_manual: bool,
    upright_height: float,
    body_height: float,
) -> PageNumber | None:
    """先看 0 度的結果(橫放頁的頁碼印在未轉正的頁尾);只有手動轉過的頁找不到時才看手動那個方向。"""
    found = find_page_number(upright, upright_height)
    if found is not None:
        return found[0], found[1], 0
    if rotation_manual and body_rotation != 0:
        found = find_page_number(body, body_height)
        if found is not None:
            return found[0], found[1], body_rotation
    return None


def _to_upright(point: tuple[float, float], rotation: int, size: tuple[float, float]) -> tuple[float, float]:
    """順時針轉了 `rotation` 度的圖上的點 → 0 度圖(寬高 `size`)上的點。"""
    (x, y), (width, height) = point, size
    if rotation == 90:
        return y, height - x
    if rotation == 180:
        return width - x, height - y
    if rotation == 270:
        return width - y, x
    return x, y


def remove_page_number(
    body: Sequence[OcrBox],
    body_rotation: int,
    number_box: OcrBox,
    number_rotation: int,
    upright_size: tuple[float, float],
) -> list[OcrBox]:
    """把頁碼從正文的框裡拿掉。同方向時就是那一個框;方向不同(頁碼取自 0 度)時看正文框的中心落在哪。"""
    if body_rotation == number_rotation:
        return [box for box in body if box != number_box]
    corners = [_to_upright(p, number_rotation, upright_size) for p in number_box.points]
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    kept: list[OcrBox] = []
    for box in body:
        x, y = _to_upright(_center(box), body_rotation, upright_size)
        if not (min(xs) <= x <= max(xs) and min(ys) <= y <= max(ys)):
            kept.append(box)
    return kept


def vote_offset(pages: Iterable[tuple[int, int | None]]) -> int | None:
    """`(pdf_page, printed_page)` 投票決定位移;票數不足或分散 → None(未知)。"""
    votes = Counter(pdf_page - printed_page for pdf_page, printed_page in pages if printed_page is not None)
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    if count < MIN_VOTES or count * 100 < MIN_SHARE_PERCENT * votes.total():
        return None
    return offset


def to_pdf_page(printed_page: int, offset: int) -> int:
    return printed_page + offset
