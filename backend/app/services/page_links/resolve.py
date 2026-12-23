"""一筆頁次屬於哪一份 PDF、是哪一頁(design D3、D4):唯一的計算處,純函式。"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.services.documents.page_numbers import to_pdf_page
from app.services.page_links.types import ORIGIN_AUTO, DocPages, Mark, Range


@dataclass(frozen=True)
class Resolved:
    document_id: int
    pdf_page: int
    printed_page: int
    out_of_range: bool


def default_document(start_ms: int, ranges: Sequence[Range], primary: int) -> int:
    """沒有個別指定時:涵蓋該時間的最後一個分界,否則主講義。"""
    covering = [r for r in ranges if r.from_ms <= start_ms]
    return max(covering, key=lambda r: r.from_ms).document_id if covering else primary


def document_of(mark: Mark, ranges: Sequence[Range], primary: int) -> int:
    if mark.document_id is not None:
        return mark.document_id
    return default_document(mark.start_ms, ranges, primary)


def auto_pdf_page(mark: Mark, document_id: int, offset: int | None) -> int:
    """自動的那一頁:更新這份 PDF 時記下的圖優先,否則由講出的頁碼換算。"""
    if mark.moved_pdf_page is not None and mark.moved_document_id == document_id:
        return mark.moved_pdf_page
    assert mark.spoken_page is not None
    return to_pdf_page(mark.spoken_page, offset or 0)


def resolve(mark: Mark, ranges: Sequence[Range], primary: int, docs: Mapping[int, DocPages]) -> Resolved:
    document_id = document_of(mark, ranges, primary)
    found = docs[document_id]
    pdf_page = mark.pdf_page if mark.pdf_page is not None else auto_pdf_page(mark, document_id, found.offset)
    spoken = mark.spoken_page
    if mark.origin == ORIGIN_AUTO and mark.pdf_page is None and spoken is not None:
        printed = spoken
    else:
        printed = pdf_page - (found.offset or 0)
    return Resolved(document_id, pdf_page, printed, not 1 <= pdf_page <= found.page_count)


def order_key(mark: Mark) -> tuple[int, bool, int, int]:
    """播放順序:時間、自動在前手動在後、句內先後、id。"""
    return mark.start_ms, mark.origin != ORIGIN_AUTO, mark.seq, mark.id or 0
