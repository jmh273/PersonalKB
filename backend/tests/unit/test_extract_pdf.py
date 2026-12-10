"""PDF 文字抽取(design D5)。預期值由規則手算、寫成字面值;夾具裡的字由夾具作者寫死。"""

import io
import re

import pytest
from pypdf import PdfReader

from app.services.documents.extract_pdf import MIN_PAGE_CHARS, extract_pdf
from app.services.documents.model import ExtractError
from tests.unit.pdf_fixture import (
    ascii_pdf,
    blank_pdf,
    cjk_identity_pdf,
    cjk_predefined_pdf,
    encrypted_pdf,
)

NO_TEXT = "這份 PDF 沒有文字(可能是掃描檔),目前不支援"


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


def test_pypdf_reads_predefined_cmap_without_tounicode_for_the_tasks_literal() -> None:
    """🔴 函式庫決定點(tasks 1.3):`cjk_predefined_pdf("預算審查")` 去掉空白後 MUST 等於「預算審查」。

    直接問 pypdf:這 4 個字低於 MIN_PAGE_CHARS,經 `extract_pdf` 會被當掃描檔拒絕(見下一條),所以決定點在這裡量。
    """
    reader = PdfReader(io.BytesIO(cjk_predefined_pdf("預算審查")))
    assert _squash(reader.pages[0].extract_text()) == "預算審查"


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
