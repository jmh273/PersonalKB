"""更新 PDF 後,手動位移能不能由「畫面相同的頁移動了幾頁」推得(design D7):純函式。"""

from collections.abc import Mapping

from app.services.documents.page_numbers import MIN_SHARE_PERCENT, MIN_VOTES


def shifted_offset(mapping: Mapping[int, int], offset: int, old_page_count: int) -> int | None:
    """新的位移;推不出(移動不一致、相同的頁不足)回 None。

    只看舊檔中有印刷頁碼(`pdf_page − offset ≥ 1`)的頁:封面之後插頁不該被判成不一致。
    """
    numbered = range(max(1, offset + 1), old_page_count + 1)
    moves = [mapping[page] - page for page in numbered if page in mapping]
    if len(set(moves)) != 1 or len(moves) < MIN_VOTES:
        return None
    if len(moves) * 100 < MIN_SHARE_PERCENT * len(numbered):
        return None
    return offset + moves[0]
