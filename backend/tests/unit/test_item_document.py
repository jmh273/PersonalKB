"""組合點與指紋(pdf-ocr D4):每頁的文字優先順序、行號,以及沒有已存文字時與舊行為逐字相同。"""

from app.models import Item, ItemFile, PdfDocument
from app.services.documents.extract_pdf import extract_pdf, read_pdf_pages
from app.services.documents.item_document import assemble, content_sha256
from app.services.documents.model import Line, PdfPage
from app.services.index.segments import source_fingerprint
from tests.unit.pdf_fixture import ascii_pdf

# sha256("doc|" + "a" * 64):升級前就有的索引指紋,改了會讓使用者整庫顯示過期
OLD_FINGERPRINT = "89e72ab5432eb03bfae7dbb2cc82cdd4cf22d8dacb2f70f798b7123bef52c51e"
# sha256("doc|" + "a" * 64 + "|pages|" + "b" * 64)
NEW_FINGERPRINT = "6424d2ccb5f285f51c06fb5850a99f97df3b4d0c3ed4e9bbab481b668ec4491f"


def page(*lines: str, kind: str = "ok") -> PdfPage:
    return PdfPage(list(lines), kind, False, None)  # type: ignore[arg-type]


def test_stored_text_wins_over_the_text_layer_and_line_numbers_are_continuous() -> None:
    layer = [page("一", "二"), page("三", "四"), page(kind="empty"), page("亂", kind="garbled"), page("五")]
    doc = assemble(layer, {3: "丙1\n\n  \n丙2\r\n丙3", 4: "丁", 5: "改過的五"})
    assert doc.doc_type == "pdf"
    assert doc.lines == [
        Line(1, "一", 1),
        Line(2, "二", 1),
        Line(3, "三", 2),
        Line(4, "四", 2),
        Line(5, "丙1", 3),
        Line(6, "丙2", 3),
        Line(7, "丙3", 3),
        Line(8, "丁", 4),
        Line(9, "改過的五", 5),
    ]


def test_an_empty_string_hides_the_layer_but_a_missing_entry_does_not() -> None:
    layer = [page("原文"), page("亂碼", kind="garbled")]
    assert [line.text for line in assemble(layer, {}).lines] == ["原文"]
    assert assemble(layer, {1: ""}).lines == []


def test_stored_pages_beyond_the_text_layer_are_included() -> None:
    assert assemble([page("一")], {3: "三"}).lines == [Line(1, "一", 1), Line(2, "三", 3)]


def test_without_stored_text_the_lines_equal_the_old_extraction() -> None:
    data = ascii_pdf(["Budget review on Wednesday", "p 2", "Third page text"])
    assert assemble(read_pdf_pages(data), {}).lines == extract_pdf(data).lines


def test_content_hash_is_empty_without_stored_text_and_follows_page_and_text() -> None:
    assert content_sha256({}) == ""
    assert content_sha256({5: "乙", 2: "甲"}) == "513e6a3f10ebc2678e0f4471646ba743d6540cbee4e811aeabe854e7d246bba3"
    assert content_sha256({1: ""}) != ""
    assert content_sha256({5: "乙", 2: "甲"}) == content_sha256({2: "甲", 5: "乙"})
    assert content_sha256({2: "甲"}) != content_sha256({3: "甲"})


def _item(content: str | None) -> Item:
    item = Item(kind="document", category_id=1, title="t", title_key="t")
    item.files = [ItemFile(role="doc_pdf", size_bytes=1, sha256="a" * 64)]
    if content is not None:
        item.pdf = PdfDocument(file_sha256="a" * 64, page_count=1, plan_rule="pdf/3", content_sha256=content)
    return item


def test_fingerprint_of_existing_documents_does_not_change() -> None:
    assert source_fingerprint(_item(None)) == OLD_FINGERPRINT
    assert source_fingerprint(_item("")) == OLD_FINGERPRINT


def test_stored_text_changes_the_fingerprint() -> None:
    assert source_fingerprint(_item("b" * 64)) == NEW_FINGERPRINT
