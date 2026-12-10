"""文件標題與檔名(design D3)。預期值由規則手算、寫成字面值。"""

import pytest

from app.services.documents.doc_names import (
    MAX_PATH_CHARS,
    MAX_TITLE_CHARS,
    pick_doc_title,
    split_doc_name,
)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("2026.Q4 業務報告.PDF", ("2026.Q4 業務報告", ".pdf", False)),
        ("草稿. .md", ("草稿", ".md", True)),
        ("a<b>.txt", ("a_b_", ".txt", True)),
        ("a\x01b.md", ("a_b", ".md", True)),
        ("con.txt", ("_con", ".txt", True)),
        ("CON.backup.md", ("_CON.backup", ".md", True)),
        ("   .md", ("未命名", ".md", True)),
        ("甲" * 120 + ".txt", ("甲" * 100, ".txt", True)),
        (".notes.md", (".notes", ".md", False)),
        ("週會.polished.txt", ("週會.polished", ".txt", False)),
    ],
)
def test_split_doc_name(filename: str, expected: tuple[str, str, bool]) -> None:
    assert split_doc_name(filename) == expected


def test_limits_are_the_documented_numbers() -> None:
    assert (MAX_TITLE_CHARS, MAX_PATH_CHARS) == (100, 259)


def test_taken_database_title_gets_a_sequence_number() -> None:
    assert pick_doc_title("報告", ".pdf", {"報告"}, []) == "報告 (2)"


def test_existing_file_with_the_same_extension_in_the_folder_is_taken() -> None:
    assert pick_doc_title("週會.polished", ".txt", set(), ["週會.polished.txt"]) == "週會.polished (2)"


def test_file_with_another_extension_does_not_take_the_title() -> None:
    assert pick_doc_title("報告", ".pdf", set(), ["報告.docx"]) == "報告"


def test_temp_file_in_the_folder_is_taken() -> None:
    assert pick_doc_title("報告", ".pdf", set(), ["報告.pdf.pkb-tmp"]) == "報告 (2)"


def test_sequence_skips_numbers_already_taken() -> None:
    assert pick_doc_title("報告", ".pdf", {"報告", "報告 (2)"}, ["報告 (3).pdf"]) == "報告 (4)"
