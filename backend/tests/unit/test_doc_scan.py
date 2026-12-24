"""文件來源讀取(design D4):只讀、不碰資料庫。預期值由規則手算、寫成字面值。"""

import hashlib
import os
from datetime import datetime
from pathlib import Path

import pytest

from app.services.documents.doc_scan import DocFile, ExistingDoc, scan_documents
from app.services.library.source_scan import SourceError
from tests.unit.vt_fixture import txt_bytes


@pytest.fixture
def kb(tmp_path: Path) -> Path:
    return tmp_path / "kb"


@pytest.fixture
def src(tmp_path: Path) -> Path:
    folder = tmp_path / "src"
    folder.mkdir()
    return folder


def _by_name(files: list[DocFile]) -> dict[str, DocFile]:
    return {f.name: f for f in files}


def test_folder_lists_only_supported_first_level_files(src: Path, kb: Path) -> None:
    for name in ("a.pdf", "b.DOCX", "c.txt", "d.md", "e.xlsx", "~$b.docx", "x.pdf.pkb-tmp"):
        (src / name).write_bytes(b"x")
    (src / "舊").mkdir()
    (src / "舊" / "f.pdf").write_bytes(b"x")
    result = scan_documents([str(src)], kb, [])
    assert [(f.name, f.doc_type) for f in result.files] == [
        ("a.pdf", "pdf"),
        ("b.DOCX", "docx"),
        ("c.txt", "txt"),
        ("d.md", "md"),
    ]
    assert result.folder == src
    assert result.preselect == []


def test_pasting_a_quoted_file_path_lists_its_folder_and_preselects_it(src: Path, kb: Path) -> None:
    (src / "a.pdf").write_bytes(b"x")
    (src / "b.pdf").write_bytes(b"y")
    result = scan_documents([f'  "{src / "a.pdf"}"  '], kb, [])
    assert result.folder == src
    assert result.preselect == ["a.pdf"]
    assert [f.name for f in result.files] == ["a.pdf", "b.pdf"]


def test_pasting_an_unsupported_single_file_is_rejected_with_the_supported_list(src: Path, kb: Path) -> None:
    (src / "舊報告.doc").write_bytes(b"x")
    with pytest.raises(SourceError) as info:
        scan_documents([str(src / "舊報告.doc")], kb, [])
    assert ".doc" in str(info.value)
    assert "PDF、.docx、.txt、.md" in str(info.value)


def test_recording_group_txt_files_are_unavailable(src: Path, kb: Path) -> None:
    (src / "週會.audio.mp3").write_bytes(b"ID3")
    (src / "週會.polished.txt").write_bytes(txt_bytes(["甲"]))
    (src / "週會.txt").write_bytes(txt_bytes(["乙"]))
    files = _by_name(scan_documents([str(src)], kb, []).files)
    assert {name: (f.status, f.reason) for name, f in files.items()} == {
        "週會.polished.txt": ("unavailable", "屬於錄音組,請用「匯入錄音」"),
        "週會.txt": ("unavailable", "屬於錄音組,請用「匯入錄音」"),
    }


def test_txt_only_group_polished_is_new_and_raw_is_rejected(src: Path, kb: Path) -> None:
    (src / "訪談.polished.txt").write_bytes(txt_bytes(["甲"]))
    (src / "訪談.txt").write_bytes(txt_bytes(["乙"]))
    files = _by_name(scan_documents([str(src)], kb, []).files)
    assert files["訪談.polished.txt"].status == "new"
    assert files["訪談.polished.txt"].reason is None
    assert files["訪談.txt"].status == "unavailable"
    assert files["訪談.txt"].reason == "這是未潤稿的逐字稿,不匯入"


def test_polished_txt_date_comes_from_the_manifest(src: Path, kb: Path) -> None:
    (src / "訪談.polished.txt").write_bytes(txt_bytes(["甲"]))
    (src / "訪談.manifest.json").write_text('{"started_at": "2026-11-02T09:30:00"}', encoding="utf-8")
    file = _by_name(scan_documents([str(src)], kb, []).files)["訪談.polished.txt"]
    assert file.recorded_at == datetime(2026, 11, 2, 9, 30, 0)
    assert file.recorded_at_source == "manifest"


def test_without_a_manifest_the_date_is_the_file_mtime(src: Path, kb: Path) -> None:
    path = src / "c.txt"
    path.write_bytes(b"x")
    stamp = datetime(2026, 5, 6, 7, 8, 9).timestamp()
    os.utime(path, (stamp, stamp))
    file = _by_name(scan_documents([str(src)], kb, []).files)["c.txt"]
    assert file.recorded_at == datetime(2026, 5, 6, 7, 8, 9)
    assert file.recorded_at_source == "mtime"


def test_same_content_as_an_existing_document_is_unavailable_and_names_it(src: Path, kb: Path) -> None:
    data = b"%PDF-same-bytes"
    (src / "a.pdf").write_bytes(data)
    existing = [ExistingDoc("document:other/a.pdf", len(data), hashlib.sha256(data).hexdigest(), "講義", "講義")]
    file = _by_name(scan_documents([str(src)], kb, existing).files)["a.pdf"]
    assert file.status == "unavailable"
    assert file.reason is not None and "講義/講義" in file.reason


def test_same_size_but_different_hash_is_still_new(src: Path, kb: Path) -> None:
    (src / "a.pdf").write_bytes(b"%PDF-aaaa")
    other = b"%PDF-bbbb"
    existing = [ExistingDoc("document:other/a.pdf", len(other), hashlib.sha256(other).hexdigest(), "講義", "講義")]
    file = _by_name(scan_documents([str(src)], kb, existing).files)["a.pdf"]
    assert (file.status, file.reason) == ("new", None)


def test_same_source_key_is_imported_when_unchanged_and_source_updated_when_changed(src: Path, kb: Path) -> None:
    (src / "a.pdf").write_bytes(b"%PDF-aaaa")
    (src / "b.md").write_bytes("甲".encode())
    first = scan_documents([str(src)], kb, [])
    keys = {f.name: f.source_key for f in first.files}
    assert keys["a.pdf"].startswith("document:")
    stored_a = hashlib.sha256(b"%PDF-aaaa").hexdigest()
    stored_b = hashlib.sha256("乙".encode()).hexdigest()  # 與現在的內容大小相同(3 位元組)、雜湊不同
    existing = [
        ExistingDoc(keys["a.pdf"], 9, stored_a, "講義", "a", item_id=11),
        ExistingDoc(keys["b.md"], 3, stored_b, "講義", "b", item_id=12),
    ]
    files = _by_name(scan_documents([str(src)], kb, existing).files)
    assert (files["a.pdf"].status, files["a.pdf"].item_id) == ("imported", 11)
    assert (files["b.md"].status, files["b.md"].item_id) == ("source_updated", 12)


def test_source_inside_the_knowledge_base_is_rejected(tmp_path: Path, kb: Path) -> None:
    inside = kb / "講義"
    inside.mkdir(parents=True)
    (inside / "a.pdf").write_bytes(b"x")
    with pytest.raises(SourceError, match="不能從知識庫本身匯入"):
        scan_documents([str(inside / "a.pdf")], kb, [])


def test_source_containing_the_knowledge_base_is_rejected(tmp_path: Path, kb: Path) -> None:
    kb.mkdir()
    with pytest.raises(SourceError, match="包含知識庫"):
        scan_documents([str(tmp_path)], kb, [])


def test_missing_path_is_rejected(tmp_path: Path, kb: Path) -> None:
    with pytest.raises(SourceError, match="找不到路徑"):
        scan_documents([str(tmp_path / "nope")], kb, [])


def test_several_files_are_preselected_in_the_given_order_without_repeats(src: Path, kb: Path) -> None:
    for name in ("a.pdf", "b.docx", "c.txt"):
        (src / name).write_bytes(name.encode())
    given = [str(src / "b.docx"), str(src / "a.pdf"), str(src / "b.docx")]
    result = scan_documents(given, kb, [])
    assert result.preselect == ["b.docx", "a.pdf"]
    assert [f.name for f in result.files] == ["a.pdf", "b.docx", "c.txt"]


def test_one_unsupported_file_rejects_the_whole_selection(src: Path, kb: Path) -> None:
    (src / "a.pdf").write_bytes(b"x")
    (src / "舊報告.doc").write_bytes(b"y")
    with pytest.raises(SourceError, match="不支援 .doc;目前支援"):
        scan_documents([str(src / "a.pdf"), str(src / "舊報告.doc")], kb, [])

