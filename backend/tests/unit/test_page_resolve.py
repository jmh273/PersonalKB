"""頁次屬於哪一份、是哪一頁(design D3、D4)。位移固定 +2(甲)與 −3(乙),不可以是 0。"""

from app.services.page_links.resolve import document_of, order_key, resolve
from app.services.page_links.types import DocPages, Mark, Range

A, B = 1, 2
DOCS = {A: DocPages(2, 71), B: DocPages(-3, 50)}


def auto(spoken: int = 31, start_ms: int = 1000, **values: object) -> Mark:
    mark = Mark(1, "auto", "active", start_ms, "句子", 0, 0, spoken)
    for key, value in values.items():
        setattr(mark, key, value)
    return mark


def b_from(start_ms: int) -> Range:
    return Range(1, B, start_ms, "分界句")


def place(mark: Mark, ranges: list[Range] | None = None, primary: int = A) -> tuple[int, int, int, bool]:
    found = resolve(mark, ranges or [], primary, DOCS)
    return found.document_id, found.pdf_page, found.printed_page, found.out_of_range


def test_the_document_comes_from_the_mark_then_the_range_then_the_primary() -> None:
    ranges = [b_from(5000)]
    assert document_of(auto(start_ms=1000), ranges, A) == A
    assert document_of(auto(start_ms=5000), ranges, A) == B  # 分界含起點那一刻
    assert document_of(auto(start_ms=4999), ranges, A) == A
    assert document_of(auto(start_ms=9000, document_id=A), ranges, A) == A  # 指定的優先


def test_the_last_range_at_or_before_the_time_wins() -> None:
    ranges = [Range(2, A, 8000, "回到甲"), b_from(5000)]
    assert [document_of(auto(start_ms=ms), ranges, A) for ms in (4000, 6000, 8000)] == [A, B, A]


def test_the_two_documents_use_their_own_offsets() -> None:
    assert place(auto(31)) == (A, 33, 31, False)
    assert place(auto(31, start_ms=6000), [b_from(5000)]) == (B, 28, 31, False)


def test_an_unknown_offset_counts_as_zero() -> None:
    assert resolve(auto(31), [], A, {A: DocPages(None, 71)}).pdf_page == 31


def test_a_chosen_page_stays_and_its_printed_number_follows_the_offset() -> None:
    assert place(auto(31, pdf_page=40, document_id=A)) == (A, 40, 38, False)
    assert place(Mark(2, "manual", "active", 0, "句", 0, 0, None, A, 40)) == (A, 40, 38, False)
    assert place(auto(31, pdf_page=40, document_id=B)) == (B, 40, 43, False)


def test_a_moved_page_beats_the_offset_but_not_a_chosen_page() -> None:
    assert place(auto(31, moved_pdf_page=34, moved_document_id=A)) == (A, 34, 31, False)
    assert place(auto(31, moved_pdf_page=34, moved_document_id=A, pdf_page=40, document_id=A)) == (A, 40, 38, False)


def test_a_moved_page_of_another_document_is_not_used() -> None:
    assert place(auto(31, moved_pdf_page=34, moved_document_id=B)) == (A, 33, 31, False)
    assert place(auto(31, moved_pdf_page=34, moved_document_id=A, document_id=B)) == (B, 28, 31, False)


def test_out_of_range_both_ends() -> None:
    assert place(auto(85)) == (A, 87, 85, True)
    assert place(auto(69)) == (A, 71, 69, False)
    assert place(auto(70)) == (A, 72, 70, True)
    assert place(auto(3, document_id=B)) == (B, 0, 3, True)
    assert place(auto(31, pdf_page=1, document_id=A)) == (A, 1, -1, False)  # 印刷頁碼小於 1:前端顯示 PDF 1


def test_play_order_is_time_then_auto_before_manual_then_position_in_the_sentence() -> None:
    later = auto(1, start_ms=2000, id=1)
    second = auto(2, seq=1, id=2)
    first = auto(3, seq=0, id=4)
    hand = Mark(3, "manual", "active", 1000, "句", 0, 0, None, A, 5)
    assert [m.id for m in sorted([later, hand, second, first], key=order_key)] == [4, 2, 3, 1]
