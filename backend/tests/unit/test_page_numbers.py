"""印刷頁碼與位移(pdf-ocr D11):抽取、來源方向、跨方向移除、投票、換算。框全是自製的。"""

import pytest

from app.services.documents.page_numbers import (
    choose_page_number,
    find_page_number,
    remove_page_number,
    to_pdf_page,
    vote_offset,
)
from app.services.ocr.protocol import OcrBox

WIDTH, HEIGHT = 1000, 2000


def box(text: str, cx: float, cy: float, *, w: float = 20, h: float = 20, score: float = 0.9) -> OcrBox:
    left, right, top, bottom = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    return OcrBox(((left, top), (right, top), (right, bottom), (left, bottom)), text, score)


def _number(*boxes: OcrBox) -> int | None:
    found = find_page_number(boxes, HEIGHT)
    return None if found is None else found[0]


@pytest.mark.parametrize(("cy", "expected"), [(1880, None), (1900, 7), (1980, 7)])
def test_only_the_bottom_five_percent_counts(cy: float, expected: int | None) -> None:
    assert _number(box("7", 500, cy)) == expected  # 1880 = 0.94、1900 = 0.95


@pytest.mark.parametrize(
    ("text", "expected"),
    [("123", 123), ("1234", None), ("１２", 12), (" 5 ", 5), ("- 5 -", None), ("5頁", None), ("", None)],
)
def test_only_a_whole_line_of_one_to_three_digits(text: str, expected: int | None) -> None:
    assert _number(box(text, 500, 1950)) == expected


def test_low_confidence_is_ignored_and_the_lowest_candidate_wins() -> None:
    assert _number(box("9", 500, 1950, score=0.49)) is None
    assert _number(box("9", 500, 1950, score=0.5)) == 9
    assert _number(box("31", 500, 1910), box("32", 500, 1970)) == 32


def test_automatic_direction_reads_the_number_only_from_the_unrotated_result() -> None:
    upright = (box("5", 500, 1950),)
    body = (box("內文", 500, 500), box("9", 500, 960))
    found = choose_page_number(upright, body, 90, rotation_manual=False, upright_height=HEIGHT, body_height=WIDTH)
    assert found is not None and (found[0], found[2]) == (5, 0)
    assert choose_page_number((), body, 90, rotation_manual=False, upright_height=HEIGHT, body_height=WIDTH) is None


def test_manual_direction_falls_back_to_the_manual_result() -> None:
    body = (box("4", 500, 1950),)
    found = choose_page_number((), body, 180, rotation_manual=True, upright_height=HEIGHT, body_height=HEIGHT)
    assert found is not None and (found[0], found[2]) == (4, 180)
    upright = (box("5", 500, 1950),)
    found = choose_page_number(upright, body, 180, rotation_manual=True, upright_height=HEIGHT, body_height=HEIGHT)
    assert found is not None and (found[0], found[2]) == (5, 0)


@pytest.mark.parametrize(
    ("rotation", "cx", "cy"),
    [
        (0, 500, 1950),
        (90, 50, 500),  # 順時針 90 度:(x, y) → (H − y, x)
        (180, 500, 50),
        (270, 1950, 500),  # 順時針 270 度:(x, y) → (y, W − x)
    ],
)
def test_the_number_is_removed_from_the_body_in_any_direction(rotation: int, cx: float, cy: float) -> None:
    number = box("5", 500, 1950)
    keep = box("內文", 300, 600)
    # 同方向時移除那一個框本身;不同方向時文字可能認成別的,靠位置移除
    same = number if rotation == 0 else box("S", cx, cy)
    assert remove_page_number((keep, same), rotation, number, 0, (WIDTH, HEIGHT)) == [keep]


def test_the_number_in_the_manual_direction_is_removed_as_the_box_itself() -> None:
    number, keep = box("4", 500, 1950), box("內文", 500, 500)
    assert remove_page_number((keep, number), 180, number, 180, (WIDTH, HEIGHT)) == [keep]


def test_offset_is_pdf_page_minus_printed_page() -> None:
    assert vote_offset([(3, 1), (4, 2), (5, 3), (6, None)]) == 2
    assert vote_offset([(1, 4), (2, 5), (3, 6)]) == -3


def test_a_single_misread_does_not_change_the_offset() -> None:
    pages = [(p, p - 2) for p in range(3, 12)] + [(12, 52)]
    assert vote_offset(pages) == 2


@pytest.mark.parametrize(
    "pages",
    [
        [(3, 1), (4, 2)],  # 票數不足
        [(3, 1), (4, 2), (5, 3), (6, 1), (7, 1), (8, 1)],  # 分散:最多 3 票只占一半
        [(1, None), (2, None)],  # 沒有頁碼
        [],
    ],
)
def test_unknown_offset_is_none_not_zero(pages: list[tuple[int, int | None]]) -> None:
    assert vote_offset(pages) is None


def test_exactly_sixty_percent_is_enough() -> None:
    assert vote_offset([(3, 1), (4, 2), (5, 3), (6, 1), (8, 1)]) == 2


def test_conversion_adds_the_offset() -> None:
    assert to_pdf_page(10, 2) == 12
    assert to_pdf_page(10, -3) == 7
