"""PDF 文字抽取(design D5)。預期值由規則手算、寫成字面值;夾具裡的字由夾具作者寫死。"""

import importlib.metadata
import io
import re

import pytest
from pypdf import PdfReader

from app.services.documents.extract_pdf import MIN_PAGE_CHARS, extract_pdf
from app.services.documents.model import ExtractError
from app.services.documents.pdf_text import classify_page
from tests.unit.pdf_fixture import (
    aes_encrypted_pdf,
    ascii_pdf,
    blank_pdf,
    cjk_identity_pages_pdf,
    cjk_identity_pdf,
    cjk_predefined_pdf,
    cns1_identity_pdf,
    encrypted_pdf,
    form_xobject_pdf,
    identity_no_tounicode_pdf,
)

NO_TEXT = "這份 PDF 沒有文字(可能是掃描檔),目前不支援"
GARBLED = "這份 PDF 抽出的文字無法辨識(可能是字型編碼問題),目前不支援"
DEVANAGARI = "कखगघङचछजझञटठडढण"  # 14 個天城文字元:ToUnicode 對到它們 = 抽出來就是亂碼
GOOD = "預算審查會議紀錄在週三舉行"


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def test_threshold_constant_is_ten() -> None:
    assert MIN_PAGE_CHARS == 10


def test_ascii_three_pages_gives_one_line_per_page_with_page_numbers() -> None:
    doc = extract_pdf(
        ascii_pdf(["Budget review on Wednesday", "Second page text", "Third page text"])
    )
    assert doc.doc_type == "pdf"
    assert [line.page for line in doc.lines] == [1, 2, 3]
    assert [line.no for line in doc.lines] == [1, 2, 3]
    assert [line.text.strip() for line in doc.lines] == [
        "Budget review on Wednesday",
        "Second page text",
        "Third page text",
    ]
    assert all(line.heading_level is None for line in doc.lines)
    assert doc.warnings == []


def test_cjk_identity_h_with_tounicode_extracts_the_exact_text() -> None:
    doc = extract_pdf(cjk_identity_pdf("會議紀錄在週三審查預算"))
    assert _squash("".join(line.text for line in doc.lines)) == "會議紀錄在週三審查預算"


def test_cjk_predefined_cmap_extracts_the_exact_text_through_extract_pdf() -> None:
    doc = extract_pdf(cjk_predefined_pdf("預算審查會議紀錄在週三舉行"))
    assert _squash("".join(line.text for line in doc.lines)) == "預算審查會議紀錄在週三舉行"


def test_four_cjk_chars_on_the_only_page_are_rejected_by_the_threshold() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(cjk_predefined_pdf("預算審查"))
    assert info.value.reason == NO_TEXT


def test_blank_pages_are_rejected_as_scanned() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(blank_pdf(3))
    assert info.value.reason == NO_TEXT


def test_three_pages_of_five_chars_are_rejected() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(ascii_pdf(["ABCDE"] * 3))
    assert info.value.reason == NO_TEXT


def test_ten_chars_on_one_page_is_accepted() -> None:
    doc = extract_pdf(ascii_pdf(["ABCDEFGHIJ"]))
    assert [line.text.strip() for line in doc.lines] == ["ABCDEFGHIJ"]


def test_nine_chars_on_one_page_is_rejected() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(ascii_pdf(["ABCDEFGHI"]))
    assert info.value.reason == NO_TEXT


def test_partial_pages_without_text_are_accepted_with_a_warning_listing_them() -> None:
    text = "Budget review on Wednesday"
    doc = extract_pdf(ascii_pdf([text, text, "", text, ""]))
    assert [line.page for line in doc.lines] == [1, 2, 4]
    assert [line.no for line in doc.lines] == [1, 2, 3]
    assert len(doc.warnings) == 1
    assert "第 3、5 頁" in doc.warnings[0]


def test_encrypted_pdf_is_rejected_with_the_password_reason() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(encrypted_pdf())
    assert info.value.reason == "這份 PDF 有密碼保護,目前不支援"


def test_garbage_is_rejected_as_unreadable() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(b"%PDF-1.4\n garbage")
    assert info.value.reason.startswith("無法讀取這份 PDF")


def test_pages_below_the_threshold_are_dropped_when_other_pages_have_text() -> None:
    """警告說「這幾頁不會被搜尋到」就必須成立:低於門檻的頁在抽取時整頁丟掉(行不進 lines)。"""
    doc = extract_pdf(ascii_pdf(["Budget review on Wednesday", "p 2"]))
    assert [(line.no, line.page) for line in doc.lines] == [(1, 1)]
    assert "p 2" not in "".join(line.text for line in doc.lines)
    assert len(doc.warnings) == 1 and "第 2 頁" in doc.warnings[0]


def test_dropped_sparse_page_never_reaches_the_segments() -> None:
    from app.services.index.doc_segmenter import segment_document

    drafts = segment_document(extract_pdf(ascii_pdf(["Budget review on Wednesday", "p 2"])), 500)
    assert [d.page for d in drafts] == [1]
    assert all("p 2" not in d.text for d in drafts)


def _joined(doc_lines: list) -> str:  # type: ignore[type-arg]
    return "".join(line.text for line in doc_lines)


def test_cns1_without_tounicode_extracts_the_exact_text() -> None:
    doc = extract_pdf(cns1_identity_pdf(GOOD))
    assert _squash(_joined(doc.lines)) == GOOD


def test_pypdf_garbles_the_cns1_fixture_and_the_guard_catches_it() -> None:
    """對照組(design D8,假設成立):pypdf 把 CID 當碼位輸出 → 亂碼,且守門判為 garbled。"""
    text = PdfReader(io.BytesIO(cns1_identity_pdf(GOOD))).pages[0].extract_text()
    assert _squash(text) != GOOD
    assert classify_page(text) == "garbled"


def test_compat_ideographs_and_kangxi_radicals_are_folded() -> None:
    doc = extract_pdf(cjk_identity_pages_pdf(["\uf90a\uf9be\u2f08預算審查會議紀錄在週三"]))
    assert len(doc.lines) == 1
    assert "金料人" in doc.lines[0].text
    for ch in _joined(doc.lines):
        cp = ord(ch)
        assert not (
            0xF900 <= cp <= 0xFAFF or 0x2F800 <= cp <= 0x2FA1F or 0x2F00 <= cp <= 0x2FDF
        )


def test_garbled_middle_page_is_dropped_with_a_warning() -> None:
    doc = extract_pdf(cjk_identity_pages_pdf([GOOD, DEVANAGARI, GOOD]))
    assert [line.page for line in doc.lines] == [1, 3]
    assert not any("\u0900" <= ch <= "\u097f" for ch in _joined(doc.lines))
    assert doc.warnings == [
        "第 2 頁抽出的文字無法辨識(可能是字型編碼問題),這幾頁不會被搜尋到"
    ]


def test_all_pages_garbled_is_rejected_with_the_garbled_reason() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(cjk_identity_pages_pdf([DEVANAGARI] * 2))
    assert info.value.reason == GARBLED


def test_empty_plus_garbled_is_rejected_as_garbled_not_as_no_text() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(cjk_identity_pages_pdf(["", DEVANAGARI]))
    assert info.value.reason == GARBLED


def test_empty_and_garbled_pages_each_get_their_own_warning() -> None:
    doc = extract_pdf(cjk_identity_pages_pdf([GOOD, "", DEVANAGARI]))
    assert doc.warnings == [
        "第 2 頁沒有文字,這幾頁不會被搜尋到",
        "第 3 頁抽出的文字無法辨識(可能是字型編碼問題),這幾頁不會被搜尋到",
    ]


def test_identity_without_tounicode_gives_cid_placeholders_and_is_rejected() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(identity_no_tounicode_pdf(12))
    assert info.value.reason == GARBLED


def test_text_inside_a_form_xobject_is_extracted() -> None:
    doc = extract_pdf(form_xobject_pdf("Budget review on Wednesday"))
    assert len(doc.lines) == 1
    assert doc.lines[0].text.strip() == "Budget review on Wednesday"


@pytest.mark.parametrize("algorithm", ["AES-256", "AES-128"])
def test_aes_encrypted_with_empty_user_password_is_extracted(algorithm: str) -> None:
    doc = extract_pdf(aes_encrypted_pdf("", algorithm))
    assert len(doc.lines) == 1
    assert doc.lines[0].text.strip() == "Budget review on Wednesday"


def test_aes_encrypted_with_a_user_password_is_rejected() -> None:
    with pytest.raises(ExtractError) as info:
        extract_pdf(aes_encrypted_pdf("pw", "AES-256"))
    assert info.value.reason == "這份 PDF 有密碼保護,目前不支援"


def test_pdfminer_version_is_pinned_to_the_constant() -> None:
    """升級套件而沒改常數(也就沒升 PDF_SEGMENTER)→ 紅,提醒升版本(design D9)。"""
    from app.services.documents import extract_pdf as module

    assert importlib.metadata.version("pdfminer.six") == module.PDFMINER_VERSION


def test_fullwidth_chars_ideographic_space_and_ligature_survive_and_only_compat_ideographs_fold() -> None:
    """抽取層守門:只還原相容表意字,不做全文 NFKC(全形英數、全形空白、連字原樣保留)。"""
    doc = extract_pdf(cjk_identity_pages_pdf(["ＡＢＣ１２３\u3000ﬁ\uf90a預算審查會議紀錄在週三"]))
    assert len(doc.lines) == 1
    text = doc.lines[0].text
    assert "ＡＢＣ１２３" in text  # 全形英數不變
    assert "\u3000" in text  # 全形空白不變
    assert "\ufb01" in text  # 連字 ﬁ 不拆成 fi
    assert "金" in text and "\uf90a" not in text  # 只有相容表意字還原
    assert "ABC123" not in text and "fi" not in text
