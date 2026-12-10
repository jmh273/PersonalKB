"""txt / md 文字抽取(design D5)。預期值由規則手算、寫成字面值。"""

import pytest

from app.services.documents.extract_text import extract_text
from app.services.documents.model import ExtractError


def _pairs(data: bytes) -> list[tuple[int, str]]:
    doc = extract_text(data, "txt")
    return [(line.no, line.text) for line in doc.lines]


def test_utf8_bom_with_crlf_keeps_blank_lines_and_original_numbers() -> None:
    assert _pairs("﻿甲\r\n\r\n乙\r\n".encode()) == [(1, "甲"), (2, ""), (3, "乙")]


def test_cp950_bytes_are_decoded() -> None:
    assert _pairs("會議紀錄".encode("cp950")) == [(1, "會議紀錄")]


def test_undecodable_bytes_are_rejected() -> None:
    with pytest.raises(ExtractError) as info:
        extract_text(b"\x81\x20\xfe", "txt")
    assert info.value.reason == "文字編碼無法辨識"


def test_whitespace_only_has_no_text() -> None:
    with pytest.raises(ExtractError) as info:
        extract_text(b" \r\n\t\r\n", "txt")
    assert info.value.reason == "這份文件沒有文字"


def test_markdown_headings_follow_atx_rules_and_skip_fenced_code() -> None:
    source = "# 甲\n內文\n## 乙\n#標籤\n####### 七\n```\n# 註解\n```\n"
    doc = extract_text(source.encode(), "md")
    levels = {line.no: line.heading_level for line in doc.lines}
    assert levels == {1: 1, 2: None, 3: 2, 4: None, 5: None, 6: None, 7: None, 8: None}


def test_hash_alone_on_a_line_is_a_level_one_heading() -> None:
    doc = extract_text(b"#\n", "md")
    assert [line.heading_level for line in doc.lines] == [1]


def test_tilde_fence_also_hides_headings() -> None:
    doc = extract_text("~~~\n# 註解\n~~~\n# 真標題\n".encode(), "md")
    assert [line.heading_level for line in doc.lines] == [None, None, None, 1]


def test_txt_never_has_headings() -> None:
    doc = extract_text("# 甲".encode(), "txt")
    assert doc.doc_type == "txt"
    assert [line.heading_level for line in doc.lines] == [None]


def test_md_keeps_the_hash_marks_in_line_text() -> None:
    doc = extract_text("## 乙".encode(), "md")
    assert doc.doc_type == "md"
    assert doc.lines[0].text == "## 乙"
