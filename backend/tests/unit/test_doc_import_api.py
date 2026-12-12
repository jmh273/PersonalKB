"""文件匯入 API(design D3、D6、D10):走 HTTP、真實 SQLite、知識庫位置在 tmp_path。"""

import os
from datetime import datetime
from pathlib import Path

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select

from app.database import async_session_factory
from app.models import ItemFile
from app.services.documents import doc_names
from app.services.documents.extract_text import extract_text
from tests.unit.doc_helpers import (
    ITEMS,
    LONG_TEXT,
    STAMP_NS,
    docx_bytes,
    import_doc,
    import_docs,
    leftovers,
    scan_docs,
    sha,
    stored_files,
    write_doc,
)
from tests.unit.pdf_fixture import (
    aes_encrypted_pdf,
    ascii_pdf,
    blank_pdf,
    cjk_identity_pages_pdf,
)
from tests.unit.vt_fixture import import_prefix, make_group, new_category


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    """測試資料庫整個 session 共用;文件有「內容重複不匯入」的判定,所以每個測試先清空。"""
    return None


NO_TEXT = "這份 PDF 沒有文字(可能是掃描檔),目前不支援"
GARBLED = "這份 PDF 抽出的文字無法辨識(可能是字型編碼問題),目前不支援"
GOOD = "預算審查會議紀錄在週三舉行"
DEVANAGARI = "कखगघङचछजझञटठडढण"  # ToUnicode 對到天城文 = 抽出來就是亂碼


async def test_partial_failure_imports_the_good_files_and_leaves_nothing_of_the_bad_one(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-講義")
    src = tmp_path / "src"
    a_bytes = ascii_pdf([LONG_TEXT, "Second page text", "Third page text"])
    a_path = write_doc(src, "a.pdf", a_bytes)
    stamp = datetime(2026, 5, 6, 7, 8, 9).timestamp()
    os.utime(a_path, (stamp, stamp))
    write_doc(src, "b.pdf", blank_pdf(2))
    write_doc(src, "c.md", "# 標題\n內文".encode())
    results = await import_docs(client, src, ["a.pdf", "b.pdf", "c.md"], category)
    by_name = {r["name"]: r for r in results}
    assert by_name["a.pdf"]["error"] is None and by_name["c.md"]["error"] is None
    assert by_name["b.pdf"]["error"] == NO_TEXT
    assert by_name["b.pdf"]["item_id"] is None
    folder = kb_dir / "doc-講義"
    assert sorted(p.name for p in folder.iterdir()) == ["a.pdf", "c.md"]  # 沒有任何 b.*(含 .pkb-tmp)

    kb_a = folder / "a.pdf"
    assert kb_a.read_bytes() == a_bytes
    assert kb_a.stat().st_mtime_ns == a_path.stat().st_mtime_ns
    item_id = int(str(by_name["a.pdf"]["item_id"]))
    assert await stored_files(item_id) == {"original_pdf": (len(a_bytes), sha(a_bytes))}
    item = (await client.get(f"{ITEMS}{item_id}")).json()
    assert (item["kind"], item["doc_type"], item["timed"], item["duration_s"]) == ("document", "pdf", False, None)
    assert item["title"] == "a"
    assert item["recorded_at"] == "2026-05-06T07:08:09"
    # 沒有 b 的紀錄:清單只有兩筆文件
    titles = sorted(row["title"] for row in (await client.get(ITEMS, params={"category_id": category})).json())
    assert titles == ["a", "c"]


async def test_same_name_from_another_folder_gets_a_sequence_and_leaves_the_first_alone(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-撞名")
    first = ascii_pdf([LONG_TEXT])
    second = ascii_pdf(["Another long sentence here"])
    write_doc(tmp_path / "s1", "a.pdf", first)
    write_doc(tmp_path / "s2", "a.pdf", second)
    await import_doc(client, tmp_path / "s1", "a.pdf", category)
    item_id = await import_doc(client, tmp_path / "s2", "a.pdf", category)
    folder = kb_dir / "doc-撞名"
    assert (await client.get(f"{ITEMS}{item_id}")).json()["title"] == "a (2)"
    assert (folder / "a (2).pdf").read_bytes() == second
    assert (folder / "a.pdf").read_bytes() == first


async def test_same_batch_with_the_same_stem_gets_a_sequence(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-同批")
    src = tmp_path / "src"
    write_doc(src, "報告.pdf", ascii_pdf([LONG_TEXT]))
    write_doc(src, "報告.docx", docx_bytes(["預算下週審查"]))
    results = await import_docs(client, src, ["報告.pdf", "報告.docx"], category)
    assert [r["title"] for r in results] == ["報告", "報告 (2)"]
    assert sorted(p.name for p in (kb_dir / "doc-同批").iterdir()) == ["報告 (2).docx", "報告.pdf"]


async def test_txt_only_group_collides_with_the_recordings_polished_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-會議")
    rec_src = tmp_path / "rec"
    make_group(rec_src, "週會", lines=("甲", "乙"))
    await import_prefix(client, rec_src, "週會", category)
    recorded = (kb_dir / "doc-會議" / "週會.polished.txt").read_bytes()
    txt_src = tmp_path / "txtonly"
    write_doc(txt_src, "週會.polished.txt", "文件版內容".encode())
    item_id = await import_doc(client, txt_src, "週會.polished.txt", category)
    assert (await client.get(f"{ITEMS}{item_id}")).json()["title"] == "週會.polished (2)"
    assert (kb_dir / "doc-會議" / "週會.polished (2).txt").read_bytes() == "文件版內容".encode()
    assert (kb_dir / "doc-會議" / "週會.polished.txt").read_bytes() == recorded


async def test_recording_imported_after_a_document_takes_a_sequence(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-會議2")
    txt_src = tmp_path / "txtonly"
    write_doc(txt_src, "週會.polished.txt", "文件版內容".encode())
    await import_doc(client, txt_src, "週會.polished.txt", category)
    rec_src = tmp_path / "rec"
    make_group(rec_src, "週會", lines=("甲", "乙"))
    rec_id = await import_prefix(client, rec_src, "週會", category)  # 階段 2 既有行為
    assert (await client.get(f"{ITEMS}{rec_id}")).json()["title"] == "週會 (2)"


async def test_pdf_with_some_empty_pages_imports_with_a_warning_naming_them(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-部分頁")
    write_doc(tmp_path / "src", "p.pdf", ascii_pdf([LONG_TEXT, LONG_TEXT, "", LONG_TEXT, ""]))
    result = (await import_docs(client, tmp_path / "src", ["p.pdf"], category))[0]
    assert result["error"] is None
    assert "第 3、5 頁" in str(result["warning"])


async def test_cleaned_title_adds_a_warning_with_the_original_name(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-清理")
    long_name = "甲" * 120 + ".md"
    write_doc(tmp_path / "src", long_name, "內文".encode())
    result = (await import_docs(client, tmp_path / "src", [long_name], category))[0]
    assert result["error"] is None
    assert result["title"] == "甲" * 100
    assert long_name in str(result["warning"])


async def test_path_longer_than_the_limit_is_refused_without_leftovers(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "doc-長路徑")
    write_doc(tmp_path / "src", "c.md", "內文".encode())
    monkeypatch.setattr(doc_names, "MAX_PATH_CHARS", 50)
    result = (await import_docs(client, tmp_path / "src", ["c.md"], category))[0]
    assert "260" in str(result["error"])
    assert list((kb_dir / "doc-長路徑").iterdir()) == []
    assert (await client.get(ITEMS, params={"category_id": category})).json() == []


async def test_source_changed_between_extraction_and_copy_fails_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "doc-變動")
    src = write_doc(tmp_path / "src", "c.md", "甲乙丙".encode())
    real_extract = extract_text

    def extract_then_tamper(data: bytes, doc_type: str) -> object:
        result = real_extract(data, doc_type)  # type: ignore[arg-type]
        src.write_bytes("甲乙丁".encode())  # 抽取之後、複製之前,來源被改了一個字(大小相同)
        return result

    monkeypatch.setattr("app.services.documents.extract.extract_text", extract_then_tamper)
    result = (await import_docs(client, tmp_path / "src", ["c.md"], category))[0]
    assert "來源檔正在變動" in str(result["error"])
    assert list((kb_dir / "doc-變動").iterdir()) == []
    assert (await client.get(ITEMS, params={"category_id": category})).json() == []


async def test_unknown_category_is_404(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    write_doc(tmp_path / "src", "c.md", "內文".encode())
    response = await client.post(
        "/api/v1/imports/documents/", json={"source_dir": str(tmp_path / "src"), "names": ["c.md"], "category_id": 999999}
    )
    assert response.status_code == 404


async def test_scan_after_import_shows_imported_then_source_updated_after_an_edit(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-更新旗標")
    src = tmp_path / "src"
    write_doc(src, "a.pdf", ascii_pdf([LONG_TEXT]))
    md = write_doc(src, "c.md", "甲乙丙".encode())
    await import_docs(client, src, ["a.pdf", "c.md"], category)
    again = await scan_docs(client, src)
    assert again["a.pdf"]["status"] == "imported"
    assert again["c.md"]["status"] == "imported"
    md.write_bytes("甲乙丁".encode())
    os.utime(md, ns=(STAMP_NS, STAMP_NS))
    changed = await scan_docs(client, src)
    assert changed["c.md"]["status"] == "source_updated"
    assert changed["a.pdf"]["status"] == "imported"
    item_id = int(str(changed["c.md"]["item_id"]))
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is True


async def test_scan_rejects_an_unsupported_single_file_with_400(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    write_doc(tmp_path / "src", "舊報告.doc", b"x")
    response = await client.post("/api/v1/imports/documents/scan", json={"path": str(tmp_path / "src" / "舊報告.doc")})
    assert response.status_code == 400
    assert response.json()["detail"] == "不支援 .doc;目前支援 PDF、.docx、.txt、.md"


# --- 2.4 覆寫更新 ---


async def _update(client: AsyncClient, item_id: int) -> Response:
    return await client.post(f"{ITEMS}{item_id}/update-from-source")


async def test_update_overwrites_the_kb_file_clears_the_flag_and_rescan_says_imported(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-更新")
    src = tmp_path / "src"
    md = write_doc(src, "c.md", "甲乙丙".encode())
    item_id = await import_doc(client, src, "c.md", category)
    md.write_bytes("甲乙丁戊".encode())
    os.utime(md, ns=(STAMP_NS, STAMP_NS))
    assert (await scan_docs(client, src))["c.md"]["status"] == "source_updated"
    response = await _update(client, item_id)
    assert response.status_code == 200, response.text
    assert (kb_dir / "doc-更新" / "c.md").read_bytes() == "甲乙丁戊".encode()
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is False
    assert await stored_files(item_id) == {"original_md": (len("甲乙丁戊".encode()), sha("甲乙丁戊".encode()))}
    assert (await scan_docs(client, src))["c.md"]["status"] == "imported"
    assert leftovers(kb_dir / "doc-更新") == []


async def test_update_refuses_a_source_that_became_a_scan_and_keeps_everything(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-變掃描")
    src = tmp_path / "src"
    original = ascii_pdf([LONG_TEXT])
    pdf = write_doc(src, "a.pdf", original)
    item_id = await import_doc(client, src, "a.pdf", category)
    pdf.write_bytes(blank_pdf(2))
    assert (await scan_docs(client, src))["a.pdf"]["status"] == "source_updated"
    response = await _update(client, item_id)
    assert response.status_code == 409
    assert response.json()["detail"] == NO_TEXT
    assert sha((kb_dir / "doc-變掃描" / "a.pdf").read_bytes()) == sha(original)
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is True
    assert leftovers(kb_dir / "doc-變掃描") == []


async def test_update_with_the_source_deleted_names_the_full_source_path(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-來源刪除")
    src = tmp_path / "src"
    md = write_doc(src, "c.md", "甲乙丙".encode())
    item_id = await import_doc(client, src, "c.md", category)
    md.unlink()
    response = await _update(client, item_id)
    assert response.status_code == 409
    assert str(md) in response.json()["detail"]
    assert (kb_dir / "doc-來源刪除" / "c.md").read_bytes() == "甲乙丙".encode()


async def test_update_failing_on_the_second_rename_restores_the_old_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "doc-改名失敗")
    src = tmp_path / "src"
    md = write_doc(src, "c.md", "甲乙丙".encode())
    item_id = await import_doc(client, src, "c.md", category)
    md.write_bytes("甲乙丁戊".encode())
    calls: list[int] = []
    real_rename = os.rename

    def fail_second(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> None:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("檔案被占用")
        real_rename(a, b)

    with monkeypatch.context() as patch:
        patch.setattr("app.services.library.kb_files.os.rename", fail_second)
        response = await _update(client, item_id)
    assert response.status_code == 409
    assert "c.md" in response.json()["detail"]
    assert (kb_dir / "doc-改名失敗" / "c.md").read_bytes() == "甲乙丙".encode()
    assert leftovers(kb_dir / "doc-改名失敗") == []


async def test_second_file_with_the_same_content_in_one_batch_is_refused_naming_the_first(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-批內重複")
    same = ascii_pdf([LONG_TEXT])
    write_doc(tmp_path / "src", "a.pdf", same)
    write_doc(tmp_path / "src", "b.pdf", same)
    results = await import_docs(client, tmp_path / "src", ["a.pdf", "b.pdf"], category)
    assert results[0]["error"] is None
    assert results[1]["item_id"] is None
    assert "doc-批內重複/a" in str(results[1]["error"])
    assert "內容" in str(results[1]["error"])
    assert sorted(p.name for p in (kb_dir / "doc-批內重複").iterdir()) == ["a.pdf"]
    assert len((await client.get(ITEMS, params={"category_id": category})).json()) == 1


# --- pdf-extract-pdfminer 2.3:亂碼頁與加密經 API 的結果 ---


async def _file_count_with_sha(digest: str) -> int:
    async with async_session_factory() as session:
        rows = await session.execute(select(ItemFile).where(ItemFile.sha256 == digest))
        return len(list(rows.scalars()))


async def test_pdf_with_a_garbled_page_imports_with_a_warning_and_the_view_drops_the_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-亂碼頁")
    write_doc(tmp_path / "src", "g.pdf", cjk_identity_pages_pdf([GOOD, DEVANAGARI, GOOD]))
    result = (await import_docs(client, tmp_path / "src", ["g.pdf"], category))[0]
    assert result["error"] is None, result
    assert "第 2 頁" in str(result["warning"]) and "無法辨識" in str(result["warning"])
    body = (await client.get(f"{ITEMS}{result['item_id']}/document")).json()
    assert {row["page"] for row in body["lines"]} == {1, 3}


async def test_pdf_with_every_page_garbled_is_refused_and_leaves_nothing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-全亂碼")
    data = cjk_identity_pages_pdf([DEVANAGARI] * 2)
    write_doc(tmp_path / "src", "g.pdf", data)
    result = (await import_docs(client, tmp_path / "src", ["g.pdf"], category))[0]
    assert result["error"] == GARBLED
    assert result["item_id"] is None
    folder = kb_dir / "doc-全亂碼"
    assert not folder.exists() or list(folder.iterdir()) == []  # 沒有任何同名檔(含 .pkb-tmp)
    assert await _file_count_with_sha(sha(data)) == 0


async def test_update_refuses_a_source_that_became_all_garbled_and_keeps_everything(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-變亂碼")
    src = tmp_path / "src"
    original = ascii_pdf([LONG_TEXT])
    pdf = write_doc(src, "a.pdf", original)
    item_id = await import_doc(client, src, "a.pdf", category)
    pdf.write_bytes(cjk_identity_pages_pdf([DEVANAGARI] * 2))
    os.utime(pdf, ns=(STAMP_NS + 1_000_000_000, STAMP_NS + 1_000_000_000))
    assert (await scan_docs(client, src))["a.pdf"]["status"] == "source_updated"
    response = await _update(client, item_id)
    assert response.status_code == 409
    assert response.json()["detail"] == GARBLED
    assert sha((kb_dir / "doc-變亂碼" / "a.pdf").read_bytes()) == sha(original)
    assert leftovers(kb_dir / "doc-變亂碼") == []


async def test_pdf_encrypted_with_an_empty_user_password_imports(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-空密碼")
    write_doc(tmp_path / "src", "e.pdf", aes_encrypted_pdf("", "AES-256"))
    item_id = await import_doc(client, tmp_path / "src", "e.pdf", category)
    body = (await client.get(f"{ITEMS}{item_id}/document")).json()
    assert [row["text"].strip() for row in body["lines"]] == ["Budget review on Wednesday"]
