"""出處代號驗證(design D10)與依據帳提示。依據帳固定 3 段。"""

from app.services.qa.citations import verify
from app.services.qa.ledger import SYSTEM_PROMPT, LedgerEntry, build_prompt

LEDGER = 3


def test_out_of_range_code_blocks_and_names_it() -> None:
    result = verify(True, "週三審查[S4]", LEDGER)
    assert result.status == "blocked"
    assert result.answer is None
    assert result.reason is not None and "S4" in result.reason


def test_fullwidth_out_of_range_code_blocks() -> None:
    result = verify(True, "週三審查［Ｓ４］", LEDGER)
    assert result.status == "blocked"
    assert result.reason is not None and "S4" in result.reason


def test_zero_is_out_of_range() -> None:
    result = verify(True, "[S0]", LEDGER)
    assert result.status == "blocked"
    assert result.reason is not None and "S0" in result.reason


def test_only_the_invalid_codes_of_a_group_are_listed() -> None:
    result = verify(True, "[S1、S4]", LEDGER)
    assert result.status == "blocked"
    assert result.reason == "回答引用了不存在的出處:S4"


def test_several_invalid_codes_are_listed_in_order_of_appearance() -> None:
    result = verify(True, "甲[S4]乙[S0]丙[S4]", LEDGER)
    assert result.reason == "回答引用了不存在的出處:S4、S0"


def test_in_range_codes_pass_unchanged() -> None:
    result = verify(True, "甲[S1]乙[S3]", LEDGER)
    assert (result.status, result.answer, result.cited) == ("answered", "甲[S1]乙[S3]", [1, 3])


def test_other_bracket_styles_and_separators_are_normalized() -> None:
    result = verify(True, "甲【S2,S3】", LEDGER)
    assert (result.status, result.answer) == ("answered", "甲[S2][S3]")


def test_fullwidth_code_with_leading_zero_normalizes() -> None:
    result = verify(True, "（Ｓ０２）", LEDGER)
    assert (result.status, result.answer, result.cited) == ("answered", "[S2]", [2])


def test_found_without_any_code_is_blocked() -> None:
    result = verify(True, "沒有出處的回答", LEDGER)
    assert result.status == "blocked"
    assert result.reason == "回答沒有附出處"


def test_not_found_discards_the_answer_even_with_codes() -> None:
    result = verify(False, "亂寫的內容[S9]", LEDGER)
    assert (result.status, result.answer, result.reason, result.cited) == ("not_found", None, None, [])


def test_bracket_with_other_text_is_out_of_range_of_the_extractor() -> None:
    # 射程:括號內混了其他文字不抽取,所以它不算出處,也不被擋;整份回答因此沒有任何有效代號。
    result = verify(True, "甲[見 S4]", LEDGER)
    assert result.status == "blocked"
    assert result.reason == "回答沒有附出處"


def test_cited_codes_follow_first_appearance_without_duplicates() -> None:
    result = verify(True, "[S3]甲[S1][S3]", LEDGER)
    assert result.status == "answered"
    assert result.cited == [3, 1]


def entries() -> list[LedgerEntry]:
    return [
        LedgerEntry(1, 11, 5, "週會", "會議", True, 75500, 80000, "預算下週審查"),
        LedgerEntry(2, 12, 5, "週會", "會議", True, 90000, 99000, "報告由小明負責"),
        LedgerEntry(3, 21, 6, "講座", "課程", False, None, None, "天氣很好"),
    ]


def test_ledger_prompt_lists_every_entry_and_nothing_else() -> None:
    prompt = build_prompt("預算何時審查", entries())
    for needle in ("S1", "S2", "S3", "週會", "講座", "預算下週審查", "報告由小明負責", "天氣很好", "預算何時審查"):
        assert needle in prompt
    assert "S4" not in prompt


def test_ledger_prompt_shows_time_only_for_timed_entries() -> None:
    prompt = build_prompt("q", entries())
    assert "時間:1:15" in prompt
    assert prompt.count("時間:") == 2


def test_system_prompt_has_the_three_rules() -> None:
    for phrase in ("只根據", "找不到", "[S"):
        assert phrase in SYSTEM_PROMPT
