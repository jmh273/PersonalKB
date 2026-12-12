"""pdf_text 的單元測試(design D3、D4):預期值皆由規則手算寫成字面值。"""

from app.services.documents.pdf_text import (
    classify_page,
    fold_compat_ideographs,
    replace_cid_placeholders,
    unexpected_chars,
)


def test_replace_cid_placeholders() -> None:
    assert replace_cid_placeholders("ab(cid:12)(cid:345)c") == "ab��c"
    assert replace_cid_placeholders("(cid:)(cid:x)") == "(cid:)(cid:x)"


def test_fold_compat_ideographs_basic() -> None:
    assert fold_compat_ideographs("金料") == "金料"
    assert fold_compat_ideographs("⼈") == "人"
    assert fold_compat_ideographs("\U0002f800") == "丽"


def test_fold_leaves_fullwidth_and_ligatures_unchanged() -> None:
    text = "ＡＢ１２，　ﬁ①"
    assert fold_compat_ideographs(text) == text


def test_fold_leaves_unified_ideograph_in_compat_block_unchanged() -> None:
    assert fold_compat_ideographs("﨎") == "﨎"


def test_fold_keeps_length_one_for_every_codepoint_in_ranges() -> None:
    for lo, hi in ((0xF900, 0xFAFF), (0x2F800, 0x2FA1F), (0x2F00, 0x2FDF)):
        for cp in range(lo, hi + 1):
            assert len(fold_compat_ideographs(chr(cp))) == 1, hex(cp)


def test_unexpected_chars_expected_scripts_are_zero() -> None:
    assert unexpected_chars("會議紀錄在週三審查預算") == 0
    assert unexpected_chars("Budget review on Wednesday") == 0
    assert unexpected_chars("日本語のテキスト") == 0
    assert unexpected_chars("한국어 텍스트") == 0
    assert unexpected_chars("∑ x² ≤ 𝑓(𝑥) α β") == 0
    assert unexpected_chars("ﬁnance ＡＢ１２，") == 0


def test_unexpected_chars_counts_foreign_scripts_and_placeholders() -> None:
    assert unexpected_chars("कखगघङ") == 5
    assert unexpected_chars("ܐܒܓܕܗ") == 5
    assert unexpected_chars("��") == 2
    assert unexpected_chars("") == 1


def test_known_limitation_thai_counts_as_unexpected() -> None:
    # 已知限制(design D4):白名單外的文字(泰文等)算非預期,不是 bug。
    assert unexpected_chars("สวัสดี") == 6


def test_classify_page_boundaries() -> None:
    assert classify_page("甲" * 9) == "empty"
    assert classify_page("甲" * 10) == "ok"
    assert classify_page("क" * 10) == "garbled"
    assert classify_page("甲" * 20 + "क" * 9) == "ok"
    assert classify_page("甲" * 20 + "क" * 10) == "garbled"
    assert classify_page("甲" * 28 + "क" * 12) == "garbled"  # n=40、u=12,恰為 0.3
    assert classify_page("甲" * 29 + "क" * 11) == "ok"  # n=40、u=11,低於 0.3


def test_classify_page_min_count_protects_short_pages() -> None:
    # 15 字、5 個私用區(比例 0.33,但個數未達最少個數)不判亂碼。
    assert classify_page("甲" * 10 + "" * 5) == "ok"


def test_classify_page_ignores_whitespace() -> None:
    assert classify_page("甲 甲　甲" * 4) == "ok"  # 空白不計,n=12


def test_known_limitation_thai_page_is_garbled() -> None:
    assert classify_page("สวัสดีครับ" * 3) == "garbled"
