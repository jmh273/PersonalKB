"""原檔與檢視資料端點(design D9、D10)。"""

from pathlib import Path

import pytest
from httpx import AsyncClient

from tests.unit.doc_helpers import ITEMS, docx_bytes, import_doc, write_doc
from tests.unit.pdf_fixture import ascii_pdf
from tests.unit.recognition_helpers import add_pdf, mixed_pdf, set_page
from tests.unit.vt_fixture import import_prefix, make_group, new_category


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def _big_pdf() -> bytes:
    data = ascii_pdf([f"Lecture notes page number {n}" for n in range(1, 31)])
    assert len(data) >= 1000
    return data


async def test_original_is_served_inline_as_pdf_with_the_chinese_file_name(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-講義")
    data = _big_pdf()
    write_doc(tmp_path / "src", "講義.pdf", data)
    item_id = await import_doc(client, tmp_path / "src", "講義.pdf", category)
    response = await client.get(f"{ITEMS}{item_id}/original")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("inline")
    assert "filename*=utf-8''" in disposition
    assert response.content == (kb_dir / "ep-講義" / "講義.pdf").read_bytes() == data


async def test_original_honours_range_requests(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "ep-range")
    data = _big_pdf()
    write_doc(tmp_path / "src", "講義.pdf", data)
    item_id = await import_doc(client, tmp_path / "src", "講義.pdf", category)
    response = await client.get(f"{ITEMS}{item_id}/original", headers={"Range": "bytes=0-99"})
    assert response.status_code == 206
    assert response.headers["content-range"] == f"bytes 0-99/{len(data)}"
    assert response.content == data[:100]


async def test_original_of_a_docx_or_a_recording_is_404_with_the_same_reason(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-非PDF")
    write_doc(tmp_path / "src", "報告.docx", docx_bytes(["預算下週審查"]))
    docx_id = await import_doc(client, tmp_path / "src", "報告.docx", category)
    make_group(tmp_path / "rec", "週會", lines=("甲", "乙"))
    rec_id = await import_prefix(client, tmp_path / "rec", "週會", category)
    for item_id in (docx_id, rec_id):
        response = await client.get(f"{ITEMS}{item_id}/original")
        assert response.status_code == 404
        assert response.json()["detail"] == "這筆沒有可開啟的 PDF 原檔"


async def test_original_missing_from_the_kb_is_404_naming_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-不在")
    write_doc(tmp_path / "src", "講義.pdf", _big_pdf())
    item_id = await import_doc(client, tmp_path / "src", "講義.pdf", category)
    (kb_dir / "ep-不在" / "講義.pdf").unlink()
    response = await client.get(f"{ITEMS}{item_id}/original")
    assert response.status_code == 404
    assert "講義.pdf" in response.json()["detail"]


async def test_document_of_a_txt_keeps_blank_lines(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "ep-txt")
    write_doc(tmp_path / "src", "筆記.txt", "甲\n\n乙\n".encode())
    item_id = await import_doc(client, tmp_path / "src", "筆記.txt", category)
    body = (await client.get(f"{ITEMS}{item_id}/document")).json()
    assert body["doc_type"] == "txt"
    assert body["title"] == "筆記"
    assert [(row["no"], row["text"]) for row in body["lines"]] == [(1, "甲"), (2, ""), (3, "乙")]


async def test_document_of_a_three_page_pdf_carries_page_numbers(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-pdf")
    write_doc(tmp_path / "src", "講義.pdf", ascii_pdf(["Budget review on Wednesday", "Second page text", "Third page text"]))
    item_id = await import_doc(client, tmp_path / "src", "講義.pdf", category)
    body = (await client.get(f"{ITEMS}{item_id}/document")).json()
    assert [row["page"] for row in body["lines"]] == [1, 2, 3]


async def test_document_of_a_recording_is_404(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "ep-錄音")
    make_group(tmp_path / "rec", "週會", lines=("甲", "乙"))
    rec_id = await import_prefix(client, tmp_path / "rec", "週會", category)
    response = await client.get(f"{ITEMS}{rec_id}/document")
    assert response.status_code == 404
    assert response.json()["detail"] == "這筆不是文件"


async def test_document_with_a_replaced_undecodable_file_is_409_with_the_reason(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-壞檔")
    write_doc(tmp_path / "src", "c.md", "# 標題".encode())
    item_id = await import_doc(client, tmp_path / "src", "c.md", category)
    (kb_dir / "ep-壞檔" / "c.md").write_bytes(b"\x81\x20\xfe")
    response = await client.get(f"{ITEMS}{item_id}/document")
    assert response.status_code == 409
    assert "文字編碼無法辨識" in response.json()["detail"]


async def test_audio_and_transcript_endpoints_reject_documents(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "ep-音訊")
    write_doc(tmp_path / "src", "c.md", "# 標題".encode())
    item_id = await import_doc(client, tmp_path / "src", "c.md", category)
    assert (await client.get(f"{ITEMS}{item_id}/audio")).status_code == 404
    assert (await client.get(f"{ITEMS}{item_id}/transcript")).status_code == 404


async def test_document_of_a_mixed_pdf_numbers_lines_continuously_and_notes_unfinished_pages(
    client: AsyncClient, kb_dir: Path
) -> None:
    """規格「混合型的行號」:第 1、2、4 頁各兩行,第 3 頁辨識出三行,第 5 頁修正成一行。"""
    stored = await add_pdf(kb_dir, mixed_pdf())
    url = f"{ITEMS}{stored.item_id}/document"
    before = (await client.get(url)).json()
    assert before["page_count"] == 5
    assert before["pages"] == [{"page": n, "state": "pending", "reason": None} for n in (3, 5)]
    await set_page(stored.item_id, 3, status="done", text="甲\n乙\n丙")
    await set_page(stored.item_id, 5, status="done", text="修正一行", edited=True)
    body = (await client.get(url)).json()
    assert [(line["no"], line["page"]) for line in body["lines"]] == [
        (1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3), (7, 3), (8, 4), (9, 4), (10, 5)
    ]
    assert body["pages"] == []
