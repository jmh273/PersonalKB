"""更新 PDF 後手動位移能不能推得(design D7)。舊位移 +2 或 −3;對照是舊頁 → 新頁。"""

import pytest

from app.services.page_links.offset_shift import shifted_offset


def moved(pages: range, by: int) -> dict[int, int]:
    return {p: p + by for p in pages}


@pytest.mark.parametrize(
    ("mapping", "offset", "count", "expected"),
    [
        (moved(range(1, 11), 2), 2, 10, 4),  # 前面插兩頁
        ({1: 1, 2: 2, **moved(range(3, 11), 1)}, 2, 10, 3),  # 封面之後插入:沒有印刷頁碼的頁不算
        ({**moved(range(1, 6), 0), **moved(range(6, 11), 1)}, 2, 10, None),  # 中間插入
        ({**moved(range(1, 5), 0), **moved(range(6, 11), -1)}, 2, 10, None),  # 中間刪除一頁
        (moved(range(2, 11), -1), 2, 10, 1),  # 刪掉封面
        ({}, 2, 10, None),  # 全部不同
        (moved(range(3, 5), 1), 2, 10, None),  # 相同的頁不足 3
        (moved(range(3, 6), 1), 2, 7, 3),  # 3 / 5 = 60%
        (moved(range(3, 6), 1), 2, 8, None),  # 3 / 6 = 50%
        (moved(range(1, 11), 2), -3, 10, -1),  # 負的位移:每一頁都有印刷頁碼
        (moved(range(1, 4), 0), 2, 3, None),  # 有印刷頁碼的只有 1 頁
    ],
)
def test_shifted_offset(mapping: dict[int, int], offset: int, count: int, expected: int | None) -> None:
    assert shifted_offset(mapping, offset, count) == expected
