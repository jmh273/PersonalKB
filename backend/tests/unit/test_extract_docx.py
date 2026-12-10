"""docx 文字抽取(design D5)。夾具在測試內以 python-docx 產生;預期值由規則手算。"""

import io

import pytest
from docx import Document
from docx.document import Document as DocumentType
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.services.documents.extract_docx import extract_docx
from app.services.documents.model import ExtractError


def _save(document: DocumentType) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _sample() -> bytes:
    document = Document()
    document.add_heading("第二章", 1)
    document.add_heading("2.1 預算", 2)
    document.add_paragraph("預算下週審查")
    document.add_paragraph("")
    table = document.add_table(rows=3, cols=3)
    for column, text in enumerate(["姓名", "職務", "地點"]):
        table.cell(0, column).text = text
    for column, text in enumerate(["王明", "業務", "台北"]):
        table.cell(1, column).text = text
    merged = table.cell(2, 0).merge(table.cell(2, 1))
    merged.text = "合計"
    table.cell(2, 2).text = "120"
    return _save(document)


def test_paragraphs_and_table_rows_are_extracted_in_body_order() -> None:
    doc = extract_docx(_sample())
    assert doc.doc_type == "docx"
    assert [(line.no, line.text, line.heading_level) for line in doc.lines] == [
        (1, "第二章", 1),
        (2, "2.1 預算", 2),
        (3, "預算下週審查", None),
        (4, "", None),
        (5, "姓名 | 職務 | 地點", None),
        (6, "王明 | 業務 | 台北", None),
        (7, "合計 | 120", None),
    ]
    assert all(line.page is None for line in doc.lines)


def test_line_break_inside_a_paragraph_becomes_a_space() -> None:
    document = Document()
    document.add_paragraph("甲\n乙")
    doc = extract_docx(_save(document))
    assert [line.text for line in doc.lines] == ["甲 乙"]


def test_custom_style_named_with_chinese_heading_is_level_one() -> None:
    document = Document()
    document.styles.add_style("標題 1", WD_STYLE_TYPE.PARAGRAPH)
    document.add_paragraph("自訂標題", style="標題 1")
    doc = extract_docx(_save(document))
    assert [(line.text, line.heading_level) for line in doc.lines] == [("自訂標題", 1)]


def test_outline_level_on_the_paragraph_gives_level_two() -> None:
    document = Document()
    paragraph = document.add_paragraph("大綱段落")
    outline = OxmlElement("w:outlineLvl")
    outline.set(qn("w:val"), "1")
    paragraph._p.get_or_add_pPr().append(outline)
    doc = extract_docx(_save(document))
    assert [(line.text, line.heading_level) for line in doc.lines] == [("大綱段落", 2)]


def test_old_doc_ole_header_is_rejected_with_the_doc_hint() -> None:
    with pytest.raises(ExtractError) as info:
        extract_docx(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504))
    assert "舊版 .doc" in info.value.reason


def test_only_empty_paragraphs_have_no_text() -> None:
    document = Document()
    document.add_paragraph("")
    document.add_paragraph("   ")
    with pytest.raises(ExtractError) as info:
        extract_docx(_save(document))
    assert info.value.reason == "這份文件沒有文字"
