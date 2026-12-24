"""文件匯入 API(design D3、D6、D10):走 HTTP、真實 SQLite、知識庫位置在 tmp_path。"""

import asyncio
import os
import socket
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models import DocPage, Item, ItemFile, PdfDocument
from app.services.documents import doc_names, pdf_render
from app.services.documents.extract_text import extract_text
from app.services.documents.recognition import plan, relocate, store, worker
from tests.fakes.fake_ocr import FakeOcr, page_spec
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
from tests.unit.recognition_helpers import document, rows
from tests.unit.scan_fixture import TextPage, build_pdf
from tests.unit.vt_fixture import import_prefix, make_group, new_category


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    """測試資料庫整個 session 共用;文件有「內容重複不匯入」的判定,所以每個測試先清空。"""
    return None


@pytest.fixture(autouse=True)
async def fake(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeOcr]:
    """元件狀態固定,不看這台機器裝了什麼。"""
    relocate.reset()
    yield FakeOcr(monkeypatch)
    await worker.stop()


NO_TEXT = "這份文件沒有文字"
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
    assert result["warning"] is None  # 完全空白的頁不用辨識,沒有話要說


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
    response = await client.post("/api/v1/imports/documents/scan", json={"paths": [str(tmp_path / "src" / "舊報告.doc")]})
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
    assert result["warning"] is None  # 元件可用:直接辨識,不附註
    await worker.stop()
    body = (await client.get(f"{ITEMS}{result['item_id']}/document")).json()
    assert {row["page"] for row in body["lines"]} == {1, 3}


async def test_pdf_with_every_page_garbled_imports_and_waits_for_recognition(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    category = await new_category(client, "doc-全亂碼")
    fake.uninstall()
    write_doc(tmp_path / "src", "g.pdf", cjk_identity_pages_pdf([DEVANAGARI] * 2))
    result = (await import_docs(client, tmp_path / "src", ["g.pdf"], category))[0]
    assert (result["error"], result["warning"]) == (None, None)
    assert result["needs_recognition"] == {
        "pages": [1, 2], "whole": True, "component": "not_installed", "action": "install"
    }
    item_id = int(str(result["item_id"]))
    assert [(r.source, r.status) for r in await rows(item_id)] == [("ocr", "pending")] * 2


async def test_update_accepts_a_source_that_became_all_garbled(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    category = await new_category(client, "doc-變亂碼")
    src = tmp_path / "src"
    pdf = write_doc(src, "a.pdf", ascii_pdf([LONG_TEXT]))
    item_id = await import_doc(client, src, "a.pdf", category)
    fake.uninstall()
    changed = cjk_identity_pages_pdf([DEVANAGARI] * 2)
    pdf.write_bytes(changed)
    os.utime(pdf, ns=(STAMP_NS + 1_000_000_000, STAMP_NS + 1_000_000_000))
    assert (await _update(client, item_id)).status_code == 200
    assert sha((kb_dir / "doc-變亂碼" / "a.pdf").read_bytes()) == sha(changed)
    assert [(r.source, r.status) for r in await rows(item_id)] == [("ocr", "pending")] * 2
    assert (await document(item_id)).file_sha256 == sha(changed)


async def test_pdf_encrypted_with_an_empty_user_password_imports(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-空密碼")
    write_doc(tmp_path / "src", "e.pdf", aes_encrypted_pdf("", "AES-256"))
    item_id = await import_doc(client, tmp_path / "src", "e.pdf", category)
    body = (await client.get(f"{ITEMS}{item_id}/document")).json()
    assert [row["text"].strip() for row in body["lines"]] == ["Budget review on Wednesday"]


# --- 掃描頁匯入與 PDF 更新(pdf-ocr D2、D8) ---


@pytest.mark.parametrize(
    ("code", "action", "noted"),
    [
        ("not_installed", "install", True),
        ("incompatible", "update", True),  # 太舊
        ("incompatible", None, True),  # 比程式新
        ("broken", "install", True),
        ("unsupported", "install", True),
        ("maintenance", None, False),
        (None, None, False),
    ],
)
async def test_import_notes_the_pages_that_need_a_component(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr,
    code: str | None, action: str | None, noted: bool,
) -> None:
    category = await new_category(client, f"doc-混合-{code}-{action}")
    if code is not None:
        fake.uninstall(code, action)
    data = build_pdf([TextPage((GOOD,)), page_spec(2), TextPage((GOOD,)), page_spec(4)])
    write_doc(tmp_path / "src", "m.pdf", data)
    result = (await import_docs(client, tmp_path / "src", ["m.pdf"], category))[0]
    assert result["error"] is None
    assert result["warning"] is None  # 元件的事不再寫進附註
    expected = {"pages": [2, 4], "whole": False, "component": code, "action": action}
    assert result["needs_recognition"] == (expected if noted else None)
    assert worker.current_item() is None or code is None


async def test_the_adjusted_name_warning_stays_beside_the_component_note(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    category = await new_category(client, "doc-改名附註")
    fake.uninstall()
    write_doc(tmp_path / "src", "講義 .pdf", build_pdf([page_spec(1)]))
    result = (await import_docs(client, tmp_path / "src", ["講義 .pdf"], category))[0]
    assert result["error"] is None, result
    assert result["title"] == "講義"
    assert result["warning"] == "檔名已調整,原檔名為「講義 .pdf」"
    assert result["needs_recognition"] == {
        "pages": [1], "whole": True, "component": "not_installed", "action": "install"
    }


async def test_a_scanned_pdf_is_recognised_right_after_import(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    category = await new_category(client, "doc-掃描")
    write_doc(tmp_path / "src", "s.pdf", build_pdf([page_spec(1), page_spec(2)]))
    item_id = await import_doc(client, tmp_path / "src", "s.pdf", category)
    await asyncio.wait_for(worker.wait_idle(), 30)
    assert [r.status for r in await rows(item_id)] == ["done", "done"]
    assert fake.pages() == [1, 2]


async def test_importing_needs_no_network(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "doc-離線")
    fake.uninstall()
    write_doc(tmp_path / "src", "s.pdf", build_pdf([page_spec(1)]))

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("匯入不可連線")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    assert (await import_docs(client, tmp_path / "src", ["s.pdf"], category))[0]["error"] is None


def _pdf(*labels: str) -> bytes:
    """掃描頁:頁面寬度依字首的數字(假 OCR 認頁用),其餘字元讓畫面不同。"""
    return build_pdf([page_spec(int(label[0]), label) for label in labels])


class Updating:
    def __init__(self, client: AsyncClient, pdf: Path, item_id: int) -> None:
        self.client, self.pdf, self.item_id = client, pdf, item_id
        self.url = f"{ITEMS}{item_id}"

    def change(self, data: bytes) -> None:
        self.pdf.write_bytes(data)
        os.utime(self.pdf, ns=(STAMP_NS + 1_000_000_000, STAMP_NS + 1_000_000_000))

    async def edit(self, pdf_page: int, text: str) -> None:
        assert (await self.client.put(f"/api/v1/items/{self.item_id}/pages/{pdf_page}", json={"text": text})).status_code == 204

    async def preview(self) -> list[int]:
        response = await self.client.post(f"{self.url}/update-preview")
        assert response.status_code == 200, response.text
        return list(response.json()["lost_edited_pages"])

    async def update(self, confirmed: list[int] | None = None) -> Response:
        body = None if confirmed is None else {"lost_edited_pages": confirmed}
        return await self.client.post(f"{self.url}/update-from-source", json=body)

    async def edits(self) -> dict[int, str]:
        return {r.pdf_page: str(r.text) for r in await rows(self.item_id) if r.edited}


async def _imported(client: AsyncClient, tmp_path: Path, name: str, data: bytes) -> Updating:
    category = await new_category(client, f"doc-{name}")
    pdf = write_doc(tmp_path / "src", f"{name}.pdf", data)
    item_id = await import_doc(client, tmp_path / "src", f"{name}.pdf", category)
    await asyncio.wait_for(worker.wait_idle(), 30)
    return Updating(client, pdf, item_id)


async def test_edits_follow_their_page_when_one_is_inserted_in_front(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    case = await _imported(client, tmp_path, "插頁", _pdf("1a", "2b", "3c"))
    await case.edit(2, "第二頁的修正")
    case.change(_pdf("4new", "1a", "2b", "3c"))
    assert await case.preview() == []
    response = await case.update()
    assert response.status_code == 200 and response.json()["edited_pages"] == 1
    assert await case.edits() == {3: "第二頁的修正"}


async def test_a_lost_edit_must_be_confirmed_and_the_rest_move(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    original = _pdf("1a", "2b", "3c")
    case = await _imported(client, tmp_path, "刪頁", original)
    await case.edit(2, "會失去")
    await case.edit(3, "會留下")
    case.change(_pdf("1a", "3c"))
    assert await case.preview() == [2]
    for confirmed in (None, [], [3]):
        refused = await case.update(confirmed)
        assert (refused.status_code, refused.json()["detail"]) == (409, "會清除的頁和剛才確認的不同,請重新確認")
    assert sha((kb_dir / "doc-刪頁" / "刪頁.pdf").read_bytes()) == sha(original)
    assert await case.edits() == {2: "會失去", 3: "會留下"}
    assert (await case.update([2])).status_code == 200
    assert await case.edits() == {2: "會留下"}


async def test_a_page_that_differs_by_one_character_loses_its_edit(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    case = await _imported(client, tmp_path, "一字", _pdf("1a", "2b"))
    await case.edit(2, "舊的修正")
    case.change(_pdf("1a", "2c"))
    assert await case.preview() == [2]


async def test_manual_rotation_and_manual_offset_survive_the_move(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    case = await _imported(client, tmp_path, "轉向", _pdf("1a", "2b"))
    url = f"/api/v1/items/{case.item_id}/pages/2/rotation"
    assert (await client.put(url, json={"rotation": 90})).status_code == 204
    await asyncio.wait_for(worker.wait_idle(), 30)
    async with async_session_factory() as db:
        found = await db.get(PdfDocument, case.item_id)
        assert found is not None
        found.page_offset, found.page_offset_manual = 7, True
        await db.commit()
    case.change(_pdf("3new", "1a", "2b"))
    assert (await case.update()).status_code == 200
    await asyncio.wait_for(worker.wait_idle(), 30)
    moved = {r.pdf_page: (r.rotation, r.rotation_manual) for r in await rows(case.item_id)}
    assert moved[3] == (90, True) and moved[2][1] is False
    assert (await document(case.item_id)).page_offset == 7


async def test_no_user_changes_means_no_page_is_compared(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = await _imported(client, tmp_path, "沒改", _pdf("1a"))
    compared: list[int] = []

    async def identity(data: bytes, pdf_page: int) -> str:
        compared.append(pdf_page)
        return str(pdf_page)

    monkeypatch.setattr(pdf_render, "page_identity", identity)
    case.change(_pdf("1b"))
    assert await case.preview() == []
    assert (await case.update()).status_code == 200
    assert compared == []


async def test_the_source_changing_after_the_preview_stops_the_update(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    case = await _imported(client, tmp_path, "又變", _pdf("1a", "2b"))
    await case.edit(2, "修正")
    case.change(_pdf("3new", "1a", "2b"))
    assert await case.preview() == []
    case.change(_pdf("1a"))
    assert (await case.update([])).status_code == 409
    assert await case.edits() == {2: "修正"}


async def test_comparing_holds_no_lock_and_edits_saved_meanwhile_move_too(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = await _imported(client, tmp_path, "比對中", _pdf("1a", "2b"))
    await case.edit(2, "原有的修正")
    other = await _imported(client, tmp_path, "別的", _pdf("5x"))
    target = await new_category(client, "doc-搬去這裡")
    case.change(_pdf("3new", "1a", "2b"))
    real, started, release = pdf_render.page_identity, asyncio.Event(), asyncio.Event()

    async def identity(data: bytes, pdf_page: int) -> str | None:
        started.set()
        await release.wait()
        return await real(data, pdf_page)

    monkeypatch.setattr(pdf_render, "page_identity", identity)
    updating = asyncio.create_task(case.update())
    await asyncio.wait_for(started.wait(), 30)
    moved = await asyncio.wait_for(client.patch(other.url, json={"category_id": target}), 5)
    assert moved.status_code == 200
    assert (await asyncio.wait_for(client.get("/api/v1/version"), 1)).status_code == 200
    await asyncio.wait_for(case.edit(1, "比對期間存的"), 5)
    release.set()
    assert (await asyncio.wait_for(updating, 30)).status_code == 200
    assert await case.edits() == {2: "比對期間存的", 3: "原有的修正"}


async def test_updating_a_pdf_without_page_data_creates_it(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr
) -> None:
    case = await _imported(client, tmp_path, "舊資料", ascii_pdf([LONG_TEXT]))
    async with async_session_factory() as db:
        await db.execute(delete(DocPage).where(DocPage.item_id == case.item_id))
        await db.execute(delete(PdfDocument).where(PdfDocument.item_id == case.item_id))
        await db.commit()
    assert await case.preview() == []
    assert (await case.update()).status_code == 200
    assert [r.source for r in await rows(case.item_id)] == ["text"]


async def test_preview_of_something_that_is_not_a_pdf_is_empty(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "doc-非PDF")
    write_doc(tmp_path / "src", "n.md", "甲乙丙".encode())
    item_id = await import_doc(client, tmp_path / "src", "n.md", category)
    response = await client.post(f"{ITEMS}{item_id}/update-preview")
    assert (response.status_code, response.json()) == (200, {"lost_edited_pages": []})


async def test_a_failing_commit_leaves_no_file_and_no_page_data(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "doc-提交失敗")
    write_doc(tmp_path / "src", "s.pdf", build_pdf([page_spec(1)]))
    real = plan.apply_plan

    async def apply_then_break(db: AsyncSession, item_id: int, sha256: str, planned: plan.Plan) -> None:
        await real(db, item_id, sha256, planned)

        async def fail() -> None:
            raise RuntimeError("commit failed")

        monkeypatch.setattr(db, "commit", fail)

    monkeypatch.setattr(plan, "apply_plan", apply_then_break)
    result = (await import_docs(client, tmp_path / "src", ["s.pdf"], category))[0]
    assert result["error"] is not None and result["item_id"] is None
    async with async_session_factory() as db:
        for model in (Item, DocPage, PdfDocument):
            assert (await db.execute(select(model))).scalars().all() == [], model.__name__
    assert not (kb_dir / "doc-提交失敗" / "s.pdf").exists()


async def test_a_failed_update_transaction_restores_the_file_and_the_pages(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = _pdf("1a", "2b")
    case = await _imported(client, tmp_path, "交易", original)
    await case.edit(2, "原有的修正")

    async def snapshot() -> list[tuple[object, ...]]:
        found = await rows(case.item_id)
        return [(r.pdf_page, r.status, r.text, r.edited, r.revision) for r in found]

    before = await snapshot()
    sha_before = (await document(case.item_id)).file_sha256
    case.change(_pdf("3new", "1a", "2b"))

    async def broken(db: object, item_id: int) -> None:
        raise OSError("寫到一半失敗")

    with monkeypatch.context() as patched:
        patched.setattr(store, "refresh_hash", broken)  # 頁資料已換掉、修正已搬,提交之前失敗
        with pytest.raises(OSError, match="寫到一半失敗"):
            await case.update()
    assert sha((kb_dir / "doc-交易" / "交易.pdf").read_bytes()) == sha(original)
    assert await snapshot() == before
    assert (await document(case.item_id)).file_sha256 == sha_before


async def test_scan_takes_several_files(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    src = tmp_path / "src"
    for name in ("a.txt", "b.md", "c.txt"):
        write_doc(src, name, f"內容 {name}".encode())
    paths = [str(src / "b.md"), str(src / "a.txt")]
    body = (await client.post("/api/v1/imports/documents/scan", json={"paths": paths})).json()
    assert (body["source_dir"], body["preselect"]) == (str(src), ["b.md", "a.txt"])
    assert [f["name"] for f in body["files"]] == ["a.txt", "b.md", "c.txt"]


@pytest.mark.parametrize("body", [{"path": "D:\\a"}, {"paths": "D:\\a"}, {}])
async def test_document_scan_rejects_the_old_body(client: AsyncClient, body: dict[str, str]) -> None:
    assert (await client.post("/api/v1/imports/documents/scan", json=body)).status_code == 422


async def test_document_scan_rejects_an_unusable_selection_with_400(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    write_doc(src, "a.txt", b"a")
    write_doc(src, "舊.doc", b"b")
    write_doc(tmp_path / "other", "b.txt", b"c")
    for paths, detail in (
        ([], "請填入來源資料夾或檔案的路徑"),
        ([str(src / "a.txt"), str(tmp_path / "other" / "b.txt")], "一次只能選同一個資料夾裡的檔案"),
        ([str(src / "a.txt"), str(src)], "一次只能選一個資料夾"),
        ([str(src / "a.txt"), str(src / "舊.doc")], "不支援 .doc;目前支援 PDF、.docx、.txt、.md"),
    ):
        response = await client.post("/api/v1/imports/documents/scan", json={"paths": paths})
        assert (response.status_code, response.json()["detail"]) == (400, detail)

