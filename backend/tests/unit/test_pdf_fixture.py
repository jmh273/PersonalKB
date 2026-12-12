"""夾具自我檢查:每個合成 PDF 都是合法 PDF、頁數正確(紅了不會誤判成抽取器的錯)。"""

import hashlib
import io

from pypdf import PdfReader

from tests.unit.pdf_fixture import (
    aes_encrypted_pdf,
    ascii_pdf,
    blank_pdf,
    cjk_identity_pdf,
    cjk_predefined_pdf,
    cns1_identity_pdf,
    encrypted_pdf,
    form_xobject_pdf,
    identity_no_tounicode_pdf,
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


def test_cns1_identity_pdf_opens() -> None:
    assert len(_reader(cns1_identity_pdf("預算審查會議紀錄在週三舉行")).pages) == 1


def test_identity_no_tounicode_pdf_opens() -> None:
    assert len(_reader(identity_no_tounicode_pdf(12)).pages) == 1


def test_form_xobject_pdf_opens() -> None:
    assert len(_reader(form_xobject_pdf("Budget review on Wednesday")).pages) == 1


def test_aes_encrypted_pdf_is_encrypted() -> None:
    reader = _reader(aes_encrypted_pdf("", "AES-256"))
    assert reader.is_encrypted is True
    assert len(reader.pages) == 1


def test_existing_cjk_identity_fixture_bytes_are_unchanged() -> None:
    # 改夾具檔之前先算好的 SHA-256(字面值):既有夾具的位元組不可變(selftest 常數與它比對)。
    digest = hashlib.sha256(cjk_identity_pdf("會議紀錄在週三審查預算")).hexdigest()
    assert digest == "ecc9a1967dbed6acbbbff74215b4915c6800b51f23500abe0576f3d802c40f89"
