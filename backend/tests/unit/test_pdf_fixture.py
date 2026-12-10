"""夾具自我檢查:每個合成 PDF 都是合法 PDF、頁數正確(紅了不會誤判成抽取器的錯)。"""

import io

from pypdf import PdfReader

from tests.unit.pdf_fixture import (
    ascii_pdf,
    blank_pdf,
    cjk_identity_pdf,
    cjk_predefined_pdf,
    encrypted_pdf,
)


def _reader(data: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(data))


def test_ascii_pdf_opens_with_the_right_page_count() -> None:
    assert len(_reader(ascii_pdf(["a", "b", "c"])).pages) == 3


def test_ascii_pdf_with_empty_page_still_counts_the_page() -> None:
    assert len(_reader(ascii_pdf(["a", "", "c"])).pages) == 3


def test_blank_pdf_opens_with_the_right_page_count() -> None:
    assert len(_reader(blank_pdf(2)).pages) == 2


def test_cjk_identity_pdf_opens() -> None:
    assert len(_reader(cjk_identity_pdf("會議紀錄在週三審查預算")).pages) == 1


def test_cjk_predefined_pdf_opens() -> None:
    assert len(_reader(cjk_predefined_pdf("預算審查")).pages) == 1


def test_encrypted_pdf_is_encrypted() -> None:
    assert _reader(encrypted_pdf()).is_encrypted is True
