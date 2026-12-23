"""頁碼抽取(design D1):例句一律自編,期望值是字面值。"""

import pytest

from app.services.page_links.extract import EXTRACT_RULE, extract_pages, find_mentions, normalize


def pages(text: str) -> list[int]:
    return extract_pages(text).pages


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("請翻到31頁", [31]),
        ("４５頁", [45]),
        ("看４５頁上半部", [45]),
        ("031頁", [31]),
        ("翻到 12 頁", [12]),
        ("第 30 頁", [30]),
        ("第2頁", [2]),
        ("第二頁", [2]),
        ("先看第二頁", [2]),
        ("第 二 頁", [2]),
        ("第一頁", [1]),
        ("第十頁", [10]),
        ("第一百零五頁", [105]),
        ("二十七頁的表格", [27]),
        ("三十頁", [30]),
        ("一百頁", [100]),
        ("十二頁", [12]),
        ("兩百零五頁", [205]),
        ("九百九十九頁", [999]),
        ("第3個62頁的例子", [62]),
        ("30到32頁", [32]),
        ("30、32頁", [32]),
        ("這本總共71頁", [71]),
    ],
)
def test_forms(text: str, expected: list[int]) -> None:
    assert pages(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "中間有一頁空白",
        "有一頁",
        "那三頁都是附圖",
        "這一頁",
        "到我們的粉絲頁留言",
        "翻到流程圖那一頁",
        "寫了3.5頁",
        "大概3．5頁",
        "12345頁",
        "十頁",
        "百頁",
        "三五頁",
        "兩三頁",
        "三一頁",
        "一百五頁",
        "廿三頁",
        "幾十頁",
        "三十多頁",
        "二十幾頁",
        "一千二百頁",
        "0頁",
        "零頁",
        "頁31",
        "第31",
        "第幾頁",
        "請看第31",
        "頁的地方",
    ],
)
def test_not_a_page(text: str) -> None:
    assert pages(text) == []


@pytest.mark.parametrize(
    ("text", "expected", "corrected"),
    [
        ("31頁,對,31頁", [31], False),
        ("41頁,44頁", [41, 44], False),
        ("41頁，44頁", [41, 44], False),
        ("31頁和40頁是不是很像", [31, 40], False),
        ("翻到41頁,44頁,對不起", [44], True),
        ("是31頁,不是30頁", [30], True),
        ("12頁,講錯,13頁", [13], True),
        ("對不起,看12頁跟13頁", [12, 13], False),
        ("看31頁,不是很清楚", [31], False),
    ],
)
def test_several_pages_on_one_line(text: str, expected: list[int], corrected: bool) -> None:
    found = extract_pages(text)
    assert (found.pages, found.corrected) == (expected, corrected)


def test_every_mention_is_counted_before_deduplication() -> None:
    assert [page for _start, _end, page in find_mentions(normalize("31頁,對,31頁,第二頁"))] == [31, 31, 2]


def test_the_rule_has_a_version() -> None:
    assert EXTRACT_RULE == "pages/1"
