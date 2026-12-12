"""文件切段(design D7)。`ExtractedDoc` 在測試內手寫;「10 字」= `"甲" * 10` 之類;預期值由規則手算。"""

from collections.abc import Sequence

from app.services.documents.model import DocType, ExtractedDoc, Line
from app.services.index.doc_segmenter import (
    DOCX_SEGMENTER,
    MARKDOWN_SEGMENTER,
    PDF_SEGMENTER,
    TEXT_SEGMENTER,
    segment_document,
    segmenter_name,
)

TEN = "甲" * 10


def _doc(doc_type: DocType, rows: Sequence[tuple[str, int | None, int | None]]) -> ExtractedDoc:
    """rows:(文字, 頁碼, 標題層級),行號依序 1 起。"""
    return ExtractedDoc(
        doc_type, [Line(no, text, page, level) for no, (text, page, level) in enumerate(rows, start=1)]
    )


def _txt(texts: list[str]) -> ExtractedDoc:
    return _doc("txt", [(text, None, None) for text in texts])


def test_segmenter_names_are_versioned_constants() -> None:
    assert (PDF_SEGMENTER, DOCX_SEGMENTER, TEXT_SEGMENTER, MARKDOWN_SEGMENTER) == (
        "pdf/3",
        "docx/1",
        "text/1",
        "markdown/1",
    )
    assert [segmenter_name(t) for t in ("pdf", "docx", "txt", "md")] == [
        "pdf/3",
        "docx/1",
        "text/1",
        "markdown/1",
    ]


def test_pdf_segments_never_cross_pages() -> None:
    doc = _doc("pdf", [(TEN, 1, None), ("乙" * 10, 2, None)])
    drafts = segment_document(doc, 25)
    assert [(d.page, d.line_from, d.line_to) for d in drafts] == [(1, 1, 1), (2, 2, 2)]
    assert [d.seq for d in drafts] == [0, 1]
    assert all(d.heading_path is None for d in drafts)


def test_pdf_lines_on_one_page_accumulate_until_the_target() -> None:
    doc = _doc("pdf", [(TEN, 1, None)] * 3 + [(TEN, 2, None)])
    drafts = segment_document(doc, 25)
    assert [(d.page, d.line_from, d.line_to) for d in drafts] == [(1, 1, 3), (2, 4, 4)]


def test_txt_paragraphs_are_separated_by_blank_lines() -> None:
    texts = [TEN, "", "乙" * 10, "", "丙" * 10, "", "丁" * 10]
    drafts = segment_document(_txt(texts), 25)
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 5), (7, 7)]
    assert drafts[0].text == "\n".join([TEN, "乙" * 10, "丙" * 10])
    assert all(d.page is None and d.heading_path is None for d in drafts)


def test_txt_one_sentence_per_line_without_blank_lines_is_split_by_lines() -> None:
    drafts = segment_document(_txt([TEN] * 6), 25)
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 3), (4, 6)]


def test_txt_long_line_stays_whole_in_its_own_segment() -> None:
    forty = "丙" * 40
    drafts = segment_document(_txt([TEN, forty, "乙" * 10]), 25)
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 1), (2, 2), (3, 3)]
    assert drafts[1].text == forty


def test_txt_line_numbers_are_original_line_numbers() -> None:
    texts = ["甲" * 5, "乙" * 5, "", "丙" * 5, "丁" * 5]
    drafts = segment_document(_txt(texts), 10)
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 2), (4, 5)]


def test_markdown_new_heading_starts_a_new_segment_with_its_path() -> None:
    doc = _doc("md", [("# 甲", None, 1), (TEN, None, None), ("", None, None), ("# 乙", None, 1), (TEN, None, None)])
    drafts = segment_document(doc, 500)
    assert [d.heading_path for d in drafts] == [["甲"], ["乙"]]
    assert drafts[0].text.startswith("# 甲")
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 2), (4, 5)]


def test_markdown_heading_only_section_makes_no_segment() -> None:
    doc = _doc("md", [("# A", None, 1), ("## B", None, 2), (TEN, None, None)])
    drafts = segment_document(doc, 500)
    assert len(drafts) == 1
    assert drafts[0].heading_path == ["A", "B"]
    assert drafts[0].line_from == 2
    assert drafts[0].text == "## B\n" + TEN


def test_markdown_content_before_the_first_heading_has_an_empty_path() -> None:
    doc = _doc("md", [(TEN, None, None), ("", None, None), ("# 甲", None, 1), (TEN, None, None)])
    drafts = segment_document(doc, 500)
    assert [d.heading_path for d in drafts] == [[], ["甲"]]


def test_markdown_fenced_code_block_is_one_unit_even_with_blank_lines_inside() -> None:
    rows = [("```", None, None), ("甲", None, None), ("", None, None), ("乙", None, None), ("```", None, None)]
    drafts = segment_document(_doc("md", rows), 500)
    assert [(d.line_from, d.line_to) for d in drafts] == [(1, 5)]
    assert drafts[0].text == "```\n甲\n\n乙\n```"


def test_docx_heading_path_comes_from_heading_levels() -> None:
    doc = _doc("docx", [("第二章", None, 1), ("2.1 預算", None, 2), ("預算下週審查", None, None)])
    drafts = segment_document(doc, 500)
    assert [d.heading_path for d in drafts] == [["第二章", "2.1 預算"]]
    assert drafts[0].text == "2.1 預算\n預算下週審查"
    assert (drafts[0].line_from, drafts[0].line_to) == (2, 3)
    assert drafts[0].page is None


def test_docx_sibling_heading_replaces_the_previous_path_at_that_level() -> None:
    rows = [("第一章", None, 1), ("甲" * 3, None, None), ("第二章", None, 1), ("乙" * 3, None, None)]
    drafts = segment_document(_doc("docx", rows), 500)
    assert [d.heading_path for d in drafts] == [["第一章"], ["第二章"]]


def test_recording_only_fields_are_always_none() -> None:
    drafts = segment_document(_txt([TEN]), 25)
    d = drafts[0]
    assert (d.start_ms, d.end_ms, d.sentence_from, d.sentence_to) == (None, None, None, None)


def test_empty_document_has_no_segments() -> None:
    assert segment_document(ExtractedDoc("txt", []), 25) == []


def test_pdf_segmenter_version_is_three_after_the_pdfminer_switch() -> None:
    assert PDF_SEGMENTER == "pdf/3"
