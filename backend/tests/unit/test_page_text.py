"""辨識文字的整理(pdf-ocr D10):信心門檻、分欄、分列、異體字。框全是自製的。"""

from app.services.documents.glyph_variants import VARIANTS
from app.services.documents.page_text import text_lines
from app.services.ocr.protocol import OcrBox


def box(text: str, left: float, top: float, w: float = 100, h: float = 20, score: float = 0.9) -> OcrBox:
    return OcrBox(((left, top), (left + w, top), (left + w, top + h), (left, top + h)), text, score)


def test_empty_input_gives_no_lines() -> None:
    assert text_lines([]) == []


def test_confidence_below_half_is_dropped() -> None:
    assert text_lines([box("低", 0, 0, score=0.49), box("剛好", 0, 100, score=0.5)]) == ["剛好"]


def test_boxes_on_one_row_are_joined_left_to_right_top_to_bottom() -> None:
    boxes = [box("第二列", 0, 60), box("右", 300, 3), box("左", 0, 0), box("  ", 0, 120)]
    assert text_lines(boxes) == ["左  右", "第二列"]


def test_row_threshold_is_half_the_median_height() -> None:
    assert text_lines([box("甲", 0, 0), box("乙", 200, 9)]) == ["甲  乙"]
    assert text_lines([box("甲", 0, 0), box("乙", 200, 10)]) == ["甲", "乙"]


def test_a_table_with_short_cells_is_not_split_into_columns() -> None:
    boxes = []
    for row, cells in enumerate([("品名", "數量", "單價")] * 6):
        boxes += [box(f"{text}{row}", col * 300, row * 40, w=60) for col, text in enumerate(cells)]
    assert text_lines(boxes)[0] == "品名0  數量0  單價0"
    assert len(text_lines(boxes)) == 6


def _two_columns(*, count: int = 6, width: float = 400, gap: float = 100) -> list[OcrBox]:
    boxes = [box(f"左{i}", 0, i * 40, w=width) for i in range(count)]
    boxes += [box(f"右{i}", width + gap, i * 40, w=width) for i in range(count)]
    return boxes


def test_two_paragraph_columns_are_read_left_then_right() -> None:
    assert text_lines(_two_columns(count=5)) == [f"左{i}" for i in range(5)] + [f"右{i}" for i in range(5)]


def test_missing_any_one_condition_keeps_a_single_column() -> None:
    merged = "左0  右0"
    # 空白不到兩倍字高
    assert text_lines(_two_columns(gap=39))[0] == merged
    assert text_lines(_two_columns(gap=40))[0] == "左0"
    # 一側不到 5 個框
    assert text_lines(_two_columns(count=4))[0] == merged
    # 一側寬度不到內容區的 30%
    narrow = [box(f"左{i}", 0, i * 40, w=200) for i in range(6)]
    narrow += [box(f"右{i}", 300, i * 40, w=600) for i in range(6)]
    assert text_lines(narrow)[0] == merged
    # 多數框比欄寬的 60% 短(像表格)
    short = [box(f"左{i}", 0, i * 40, w=400 if i < 3 else 200) for i in range(6)]
    short += [box(f"右{i}", 500, i * 40, w=400) for i in range(6)]
    assert text_lines(short)[0] == merged


def test_a_line_spanning_both_columns_keeps_a_single_column() -> None:
    boxes = [box("跨欄標題", 0, -60, w=900), *_two_columns()]
    assert text_lines(boxes)[1] == "左0  右0"


def test_known_variants_become_standard_and_one_to_many_characters_stay() -> None:
    assert text_lines([box("虚黄后云台里", 0, 0)]) == ["虛黃后云台里"]


def test_variant_table_is_one_to_one_single_characters_without_chains() -> None:
    assert VARIANTS["虚"] == "虛" and VARIANTS["黄"] == "黃"
    for wrong, right in VARIANTS.items():
        assert len(wrong) == 1 and len(right) == 1 and wrong != right
        assert right not in VARIANTS
    assert not set(VARIANTS) & set("后云里台干面只余")  # 一對多的字不轉
