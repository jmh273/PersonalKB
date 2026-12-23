"""更新來源時的頁面配對(pdf-ocr D8)。字母代表一頁畫面的識別;None = 沒有識別;回傳舊頁 → 新頁(1 起)。"""

import pytest

from app.services.documents.page_match import match_pages


def pages(spec: str) -> list[str | None]:
    return [None if ch == "-" else ch for ch in spec]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("abc", "abc", {1: 1, 2: 2, 3: 3}),  # 不變
        ("abc", "xabc", {1: 2, 2: 3, 3: 4}),  # 前面插入
        ("abcd", "acd", {1: 1, 3: 2, 4: 3}),  # 中間刪除
        ("abcd", "acbd", {1: 1, 2: 3, 3: 2, 4: 4}),  # 頁序對調
        ("abc", "abz", {1: 1, 2: 2}),  # 只改最後一頁
    ],
    ids=["不變", "前面插入", "中間刪除", "頁序對調", "改一頁"],
)
def test_unique_pages_follow_their_content(old: str, new: str, expected: dict[int, int]) -> None:
    assert match_pages(pages(old), pages(new)) == expected


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("xAAy", "zxAAy", {1: 2, 2: 3, 3: 4, 4: 5}),  # 重複頁後移:依先後順序,不是先看同頁碼
        ("AAb", "xAAb", {1: 2, 2: 3, 3: 4}),
        ("xAAAy", "xAAy", {1: 1, 2: 2, 3: 3, 5: 4}),  # 張數不同:只配同頁碼
        ("xAsAy", "xAAy", {1: 1, 2: 2, 4: 3, 5: 4}),  # 刪掉重複頁中間的分隔頁:它沒配到就不是分組邊界
        ("AAA", "AAA", {1: 1, 2: 2, 3: 3}),  # 整份相同畫面
        ("AAA", "AAAA", {1: 1, 2: 2, 3: 3}),
        ("AxAy", "zAxAAy", {1: 2, 2: 3, 4: 6}),  # 分組看前後鄰居:檔頭那組張數沒變就跟著後移
    ],
    ids=["重複後移", "檔頭重複", "少一張", "刪分隔頁", "全相同", "全相同多一張", "分組"],
)
def test_duplicate_pages(old: str, new: str, expected: dict[int, int]) -> None:
    assert match_pages(pages(old), pages(new)) == expected


def test_pages_without_identity_never_match() -> None:
    assert match_pages(pages("a-b"), pages("a-b")) == {1: 1, 3: 3}
    assert match_pages(pages("---"), pages("---")) == {}


@pytest.mark.parametrize(("old", "new"), [("AAbAA", "AAAAb"), ("abAAcA", "AAAcba"), ("AA", "A"), ("A", "AA")])
def test_the_result_is_one_to_one_and_only_pairs_identical_pages(old: str, new: str) -> None:
    result = match_pages(pages(old), pages(new))
    assert len(set(result.values())) == len(result)
    assert all(old[a - 1] == new[b - 1] for a, b in result.items())
