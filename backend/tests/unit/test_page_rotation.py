"""橫放判斷(pdf-ocr D9):由未過濾的框決定要不要試轉、由 90 與 270 度的結果選方向。"""

from app.services.documents.page_rotation import choose_rotation, needs_rotation_probe
from app.services.ocr.protocol import OcrBox


def box(w: float, h: float, text: str = "字", score: float = 0.9) -> OcrBox:
    return OcrBox(((0, 0), (w, 0), (w, h), (0, h)), text, score)


WIDE, TALL = box(100, 20), box(20, 100)


def test_both_kinds_of_sideways_pages_look_the_same_at_zero_degrees_and_trigger() -> None:
    assert needs_rotation_probe([TALL] * 10)


def test_half_of_the_boxes_tall_triggers_and_less_does_not() -> None:
    assert needs_rotation_probe([TALL] * 50 + [WIDE] * 50)
    assert not needs_rotation_probe([TALL] * 49 + [WIDE] * 51)


def test_tall_means_more_than_one_and_a_half_times_the_width() -> None:
    assert not needs_rotation_probe([box(20, 30)])
    assert needs_rotation_probe([box(20, 31)])


def test_no_boxes_does_not_trigger() -> None:
    assert not needs_rotation_probe([])


def test_low_confidence_tall_boxes_are_counted() -> None:
    """實測形態:信心 >= 0.5 的 16 框只有 7 個直框,加上 23 個低信心直框才過半。先過濾就不會觸發。"""
    boxes = [box(20, 100, score=0.9)] * 7 + [box(100, 20, score=0.9)] * 9 + [box(20, 100, score=0.1)] * 23
    assert needs_rotation_probe(boxes)


def test_the_higher_scoring_side_wins() -> None:
    low, high = [box(100, 20, "短", 0.5)], [box(100, 20, "比較長的一行", 0.9)]
    assert choose_rotation({90: high, 270: low}) == 90
    assert choose_rotation({90: low, 270: high}) == 270


def test_zero_degrees_never_competes_even_with_the_highest_score() -> None:
    results = {0: [box(100, 20, "字" * 628, 1.0)], 90: [box(100, 20, "字" * 74, 1.0)], 270: [box(100, 20, "字" * 610, 1.0)]}
    assert choose_rotation(results) == 270


def test_a_tie_picks_90() -> None:
    assert choose_rotation({270: [WIDE], 90: [WIDE]}) == 90
    assert choose_rotation({90: [], 270: []}) == 90


def test_upright_vertical_text_also_triggers_known_limitation() -> None:
    """已知限制(D9):正立的直排文字頁 12 個框全直,一樣觸發(之後多半被轉成 270 度),只能手動轉正。"""
    assert needs_rotation_probe([TALL] * 12)
