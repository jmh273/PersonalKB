"""更新來源時,舊檔的哪一頁對到新檔的哪一頁(pdf-ocr D8):算兩檔每頁的畫面識別再配對。

只讀不寫、不持有任何鎖;一頁一次提交給算繪執行緒,前景的頁面圖可以插隊。
最近一次的結果以(舊雜湊、新雜湊)為鍵留在記憶體,預先檢查與真正更新只算一次。
"""

from app.services.documents import pdf_render
from app.services.documents.page_match import match_pages

_latest: tuple[tuple[str, str], dict[int, int]] | None = None


async def _identities(data: bytes) -> list[str | None]:
    try:
        count = await pdf_render.page_count(data)
    except pdf_render.RenderError:
        return []
    return [await pdf_render.page_identity(data, pdf_page) for pdf_page in range(1, count + 1)]


async def page_mapping(old: bytes, new: bytes, key: tuple[str, str]) -> dict[int, int]:
    """舊 pdf_page → 新 pdf_page;不在其中 = 沒有對應。"""
    global _latest
    if _latest is None or _latest[0] != key:
        _latest = (key, match_pages(await _identities(old), await _identities(new)))
    return _latest[1]


def reset() -> None:
    global _latest
    _latest = None
