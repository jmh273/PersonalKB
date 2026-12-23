"""文件切段接上索引(design D7):假傳輸層、階段 3 的 `jobs.kick`/`wait_idle`。

預期值依規則手算:每頁一行 26 字的 PDF → 每頁一段;docx/md 依標題分節;txt 兩個短段落合成一段(遠小於 500 字)。
"""

import ast
import asyncio
import hashlib
import io
import os
import threading
from pathlib import Path

import pytest
from docx import Document
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import Item, ItemIndex, Segment
from app.services.documents.model import ExtractedDoc
from app.services.documents.recognition import worker
from app.services.index import doc_segmenter, jobs, state
from app.services.index import segments as segments_service
from app.services.index.segmenter import SegmentDraft
from tests.fakes.fake_ocr import FakeOcr, fake_pdf
from tests.fakes.fake_transport import FakeTransport, hash_vector
from tests.unit.doc_helpers import ITEMS, STAMP_NS, import_doc, sha, write_doc
from tests.unit.pdf_fixture import ascii_pdf, cjk_identity_pages_pdf
from tests.unit.recognition_helpers import TEXT_1, add_pdf, mixed_pdf, rows, set_page
from tests.unit.scan_fixture import build_pdf
from tests.unit.vt_fixture import new_category

KEY = "k" * 35 + "WXYZ"

pytestmark = pytest.mark.usefixtures("real_index_jobs")


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


@pytest.fixture
async def indexed(client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport) -> FakeTransport:
    fake_transport.vector_fn = hash_vector
    assert (await client.put("/api/v1/settings/key", json={"key": KEY})).status_code == 200
    return fake_transport


async def _segments(item_id: int) -> list[Segment]:
    async with async_session_factory() as db:
        rows = await db.execute(select(Segment).where(Segment.item_id == item_id).order_by(Segment.seq))
        return list(rows.scalars())


async def _index_row(item_id: int) -> ItemIndex:
    async with async_session_factory() as db:
        row = await db.get(ItemIndex, item_id)
    assert row is not None
    return row


async def _item_state(item_id: int) -> str:
    async with async_session_factory() as db:
        analysis = await state.analyze(db, *jobs.queue_snapshot())
    return analysis.items[item_id].state


async def _import_and_index(client: AsyncClient, tmp_path: Path, category: int, name: str, data: bytes) -> int:
    write_doc(tmp_path / "src", name, data)
    item_id = await import_doc(client, tmp_path / "src", name, category)  # 路由成功後會 kick
    await jobs.wait_idle()
    return item_id


async def test_three_page_pdf_gets_one_segment_per_page(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "di-講義")
    pdf = ascii_pdf(["Budget review on Wednesday", "Second page long text", "Third page long text"])
    item_id = await _import_and_index(client, tmp_path, category, "講義.pdf", pdf)
    segments = await _segments(item_id)
    assert [s.page for s in segments] == [1, 2, 3]
    assert all(s.heading_path is None and s.start_ms is None for s in segments)
    assert (await _index_row(item_id)).segmenter == "pdf/3"
    assert await _item_state(item_id) == "ready"


async def test_docx_segment_carries_its_heading_path(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    document = Document()
    document.add_heading("第二章", 1)
    document.add_heading("2.1 預算", 2)
    document.add_paragraph("預算下週審查")
    buffer = io.BytesIO()
    document.save(buffer)
    category = await new_category(client, "di-docx")
    item_id = await _import_and_index(client, tmp_path, category, "報告.docx", buffer.getvalue())
    segments = await _segments(item_id)
    target = [s for s in segments if "預算下週審查" in s.text]
    assert len(target) == 1
    assert target[0].heading_path == '["第二章", "2.1 預算"]'
    assert (await _index_row(item_id)).segmenter == "docx/1"


async def test_txt_with_two_short_paragraphs_is_one_segment_with_line_range(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "di-txt")
    item_id = await _import_and_index(client, tmp_path, category, "筆記.txt", "甲甲\n\n乙乙\n".encode())
    segments = await _segments(item_id)
    assert len(segments) == 1
    assert (segments[0].line_from, segments[0].line_to, segments[0].page) == (1, 3, None)
    assert segments[0].text == "甲甲\n乙乙"
    assert (await _index_row(item_id)).segmenter == "text/1"


async def test_markdown_segments_carry_heading_path_and_line_numbers(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "di-md")
    item_id = await _import_and_index(
        client, tmp_path, category, "筆記.md", "# 甲\n內文一\n\n# 乙\n內文二\n".encode()
    )
    segments = await _segments(item_id)
    assert [(s.heading_path, s.line_from, s.line_to) for s in segments] == [
        ('["甲"]', 1, 2),
        ('["乙"]', 4, 5),
    ]
    assert (await _index_row(item_id)).segmenter == "markdown/1"


async def test_embedding_text_starts_with_the_category_and_title_prefix(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "講義")
    await _import_and_index(client, tmp_path, category, "筆記.txt", "甲甲\n\n乙乙\n".encode())
    assert indexed.embedded_texts == ["title: 講義 / 筆記 | text: 甲甲\n乙乙"]


async def test_updated_markdown_is_pending_right_after_the_update_and_new_text_after_it_settles(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "di-更新")
    md = write_doc(tmp_path / "src", "c.md", "# 舊\n舊內文".encode())
    item_id = await import_doc(client, tmp_path / "src", "c.md", category)
    await jobs.wait_idle()
    assert "舊內文" in (await _segments(item_id))[0].text
    md.write_bytes("# 新\n新內文".encode())
    os.utime(md, ns=(STAMP_NS, STAMP_NS))
    response = await client.post(f"{ITEMS}{item_id}/update-from-source")
    assert response.status_code == 200, response.text
    assert await _item_state(item_id) in ("queued", "running", "stale")
    await jobs.wait_idle()
    texts = [s.text for s in await _segments(item_id)]
    assert any("新內文" in t for t in texts) and not any("舊內文" in t for t in texts)
    assert await _item_state(item_id) == "ready"


async def test_bumping_the_pdf_segmenter_version_makes_pdf_items_stale(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "di-版本")
    item_id = await _import_and_index(client, tmp_path, category, "講義.pdf", ascii_pdf(["Budget review on Wednesday"]))
    assert await _item_state(item_id) == "ready"
    monkeypatch.setattr(doc_segmenter, "PDF_SEGMENTER", "pdf/4")
    assert await _item_state(item_id) == "stale"


async def test_an_index_row_written_by_the_old_pdf_segmenter_is_stale(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    category = await new_category(client, "di-舊版")
    item_id = await _import_and_index(client, tmp_path, category, "講義.pdf", ascii_pdf(["Budget review on Wednesday"]))
    assert await _item_state(item_id) == "ready"
    async with async_session_factory() as db:
        row = await db.get(ItemIndex, item_id)
        assert row is not None
        row.segmenter = "pdf/1"
        await db.commit()
    assert await _item_state(item_id) == "stale"


async def test_pdf_indexed_by_the_previous_extractor_is_stale_until_recomputed(
    client: AsyncClient, tmp_path: Path, indexed: FakeTransport
) -> None:
    """升級後的既有 PDF(item_index.segmenter 仍是 pdf/2):過期、不參與檢索;重算後以新規則切段(design D7)。"""
    category = await new_category(client, "di-升級")
    pdf = ascii_pdf(["Budget review on Wednesday", "Second page long text", "Third page long text"])
    pdf_id = await _import_and_index(client, tmp_path, category, "舊.pdf", pdf)
    md_id = await _import_and_index(client, tmp_path, category, "新.md", "# 標題\n內文".encode())
    async with async_session_factory() as db:
        row = await db.get(ItemIndex, pdf_id)
        assert row is not None
        row.segmenter = "pdf/2"  # 模擬升級前索引的項目
        await db.commit()
    async with async_session_factory() as db:
        analysis = await state.analyze(db, *jobs.queue_snapshot())
    assert analysis.items[pdf_id].state == "stale" and analysis.items[pdf_id].usable is False
    assert analysis.items[md_id].state == "ready"
    estimate = await jobs.estimate()  # estimate 會先重切段,所以上面的 analyze MUST 在它之前
    assert estimate.segments == 3  # 只含 PDF 的三段
    jobs.rebuild()
    await jobs.wait_idle()
    assert (await _index_row(pdf_id)).segmenter == "pdf/3"
    assert await _item_state(pdf_id) == "ready"
    assert [s.page for s in await _segments(pdf_id)] == [1, 2, 3]


async def _legacy_pdf_indexed_by_an_old_rule(kb_dir: Path, replaced_with: bytes) -> tuple[int, Path]:
    """升級前匯入(沒有頁資料)、以舊規則索引過的 PDF,原檔現在是 `replaced_with`。"""
    stored = await add_pdf(kb_dir, ascii_pdf(["Budget review on Wednesday"]), "舊", planned=False)
    jobs.kick([stored.item_id])
    await jobs.wait_idle()
    stored.path.write_bytes(replaced_with)
    async with async_session_factory() as db:
        row = await db.get(ItemIndex, stored.item_id)
        assert row is not None
        row.segmenter = "pdf/2"
        await db.commit()
    jobs.rebuild()
    await jobs.wait_idle()
    return stored.item_id, stored.path


async def test_recompute_fails_with_a_reason_when_the_new_rules_cannot_read_the_pdf_and_keeps_item_and_file(
    client: AsyncClient, kb_dir: Path, indexed: FakeTransport
) -> None:
    """kb-index「新規則下抽取失敗」:原檔損毀 → 重算後索引失敗並附原因,項目與原檔保留。"""
    broken = b"%PDF-1.4\n broken"
    pdf_id, path = await _legacy_pdf_indexed_by_an_old_rule(kb_dir, broken)
    async with async_session_factory() as db:
        analysis = await state.analyze(db, *jobs.queue_snapshot())
        assert await db.get(Item, pdf_id) is not None
    info = analysis.items[pdf_id]
    assert info.state == "failed"
    assert info.reason is not None and "舊.pdf" in info.reason and "無法讀取" in info.reason
    assert info.usable is False
    assert (await _index_row(pdf_id)).error_code == "source_unreadable"
    assert path.read_bytes() == broken


async def test_new_rules_reading_every_page_as_garbled_queue_them_for_recognition(
    client: AsyncClient, kb_dir: Path, indexed: FakeTransport
) -> None:
    """kb-index「新規則下整份抽出亂碼」:各頁待辨識、亂碼不進段落、項目與原檔保留。"""
    garbled = cjk_identity_pages_pdf(["कखगघङचछजझञटठडढण"] * 2)
    pdf_id, path = await _legacy_pdf_indexed_by_an_old_rule(kb_dir, garbled)
    assert [(r.source, r.status) for r in await rows(pdf_id)] == [("ocr", "pending")] * 2
    assert await _segments(pdf_id) == []
    assert (await _index_row(pdf_id)).error_code is None
    assert path.read_bytes() == garbled


# --- pdf-ocr D4:檢視、切段、出處行號取自同一份組合結果 ---


async def _document_lines(client: AsyncClient, item_id: int) -> list[dict[str, object]]:
    response = await client.get(f"/api/v1/items/{item_id}/document")
    assert response.status_code == 200, response.text
    return list(response.json()["lines"])


async def test_mixed_pdf_segments_and_view_share_the_line_numbers(
    client: AsyncClient, kb_dir: Path, indexed: FakeTransport
) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    await set_page(stored.item_id, 3, status="done", text="辨識一\n\n辨識二\n辨識三")
    await set_page(stored.item_id, 5, status="done", edited=True, text="修正成一行")
    jobs.kick([stored.item_id])
    await jobs.wait_idle()
    lines = await _document_lines(client, stored.item_id)
    assert [line["page"] for line in lines] == [1, 1, 2, 2, 3, 3, 3, 4, 4, 5]
    segments = await _segments(stored.item_id)
    assert [(s.page, s.line_from, s.line_to) for s in segments] == [
        (1, 1, 2),
        (2, 3, 4),
        (3, 5, 7),
        (4, 8, 9),
        (5, 10, 10),
    ]
    for segment in segments:
        assert segment.line_from is not None and segment.line_to is not None
        picked = [str(x["text"]).strip() for x in lines[segment.line_from - 1 : segment.line_to]]
        assert segment.text == "\n".join(picked)


async def test_an_edit_during_segmentation_is_not_marked_as_current(
    kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    await set_page(stored.item_id, 3, status="done", text="舊的文字")
    original = doc_segmenter.segment_document
    reached, resume = threading.Event(), threading.Event()

    def stalled(doc: ExtractedDoc, target: int) -> list[SegmentDraft]:
        reached.set()
        assert resume.wait(5)
        return original(doc, target)

    monkeypatch.setattr(doc_segmenter, "segment_document", stalled)

    async def ensure() -> None:
        async with async_session_factory() as db:
            await segments_service.ensure_segments(db, stored.item_id)

    task = asyncio.create_task(ensure())
    assert await asyncio.to_thread(reached.wait, 5)
    await set_page(stored.item_id, 3, text="新的文字")
    resume.set()
    await task
    async with async_session_factory() as db:
        item = await db.get(Item, stored.item_id)
        assert item is not None
        assert segments_service.needs_resegment(item, await db.get(ItemIndex, stored.item_id))


async def test_a_pdf_without_page_data_keeps_the_old_fingerprint_after_indexing(
    client: AsyncClient, kb_dir: Path, indexed: FakeTransport
) -> None:
    stored = await add_pdf(kb_dir, ascii_pdf(["Budget review on Wednesday"]), planned=False)
    jobs.kick([stored.item_id])
    await jobs.wait_idle()
    expected = hashlib.sha256(f"doc|{sha(stored.data)}".encode()).hexdigest()
    assert (await _index_row(stored.item_id)).source_sha256 == expected
    assert await _item_state(stored.item_id) == "ready"


def test_only_the_listed_modules_extract_text() -> None:
    """檢視與切段只准經過 `load_document`;射程:看不到動態呼叫。"""
    names = {"extract_document", "extract_pdf", "read_pdf_pages"}
    callers: set[tuple[str, str]] = set()
    app_dir = Path(segments_service.__file__).resolve().parents[2]
    for path in app_dir.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call | ast.Attribute | ast.Name):
                continue
            found = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", None)
            if found in names:
                callers.add((path.relative_to(app_dir).as_posix(), found))
    assert callers == {
        ("services/documents/extract.py", "extract_pdf"),
        ("services/documents/extract_pdf.py", "read_pdf_pages"),
        ("services/documents/item_document.py", "extract_document"),
        ("services/documents/item_document.py", "read_pdf_pages"),
        ("services/documents/recognition/plan.py", "read_pdf_pages"),
        ("services/documents/doc_imports.py", "extract_document"),
    }


async def test_recognising_again_with_the_same_result_recomputes_no_vector(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await client.put("/api/v1/settings/key", json={"key": KEY})).status_code == 200
    FakeOcr(monkeypatch)
    stored = await add_pdf(kb_dir, fake_pdf(2))
    try:
        worker.enqueue(stored.item_id)
        await asyncio.wait_for(worker.wait_idle(), 30)
        await asyncio.wait_for(jobs.wait_idle(), 30)
        ids = [s.id for s in await _segments(stored.item_id)]
        assert ids and fake_transport.embed_calls
        # 之後再索引一筆:否則 SQLite 重切段時會重用同一批段落 id,看不出有沒有被換掉
        later = await add_pdf(kb_dir, build_pdf([TEXT_1]), "後來的")
        jobs.kick([later.item_id])
        await asyncio.wait_for(jobs.wait_idle(), 30)
        assert max(s.id for s in await _segments(later.item_id)) > max(ids)
        fake_transport.embed_calls.clear()

        response = await client.put(f"/api/v1/items/{stored.item_id}/recognition", json={"scope": "all"})
        assert response.status_code == 202
        await asyncio.wait_for(worker.wait_idle(), 30)
        await asyncio.wait_for(jobs.wait_idle(), 30)
        assert [r.status for r in await rows(stored.item_id)] == ["done", "done"]
        assert len(fake_transport.embed_calls) == 0
        assert [s.id for s in await _segments(stored.item_id)] == ids
    finally:
        await worker.stop()


async def test_lines_stay_consistent_when_an_earlier_page_gets_text_later(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeOcr(monkeypatch)
    fake.uninstall()
    stored = await add_pdf(kb_dir, mixed_pdf())
    # 一頁一段,段落與行號的對應才看得出每一頁
    monkeypatch.setattr(doc_segmenter, "DOC_TARGET_CHARS", 20)

    async def check() -> dict[int, list[tuple[int, int]]]:
        jobs.kick([stored.item_id])
        await asyncio.wait_for(jobs.wait_idle(), 30)
        lines = await _document_lines(client, stored.item_id)
        assert [x["no"] for x in lines] == list(range(1, len(lines) + 1))
        spans: dict[int, list[tuple[int, int]]] = {}
        for segment in await _segments(stored.item_id):
            assert segment.page is not None and segment.line_from is not None and segment.line_to is not None
            picked = lines[segment.line_from - 1 : segment.line_to]
            assert {x["page"] for x in picked} == {segment.page}
            assert "".join(str(x["text"]).strip() for x in picked) == segment.text.replace("\n", "")
            spans.setdefault(segment.page, []).append((segment.line_from, segment.line_to))
        return spans

    before = await check()
    assert sorted(before) == [1, 2, 4]
    await set_page(stored.item_id, 3, status="done", text="第三頁後來才辨識出的預算審查文字")
    after = await check()
    assert sorted(after) == [1, 2, 3, 4]
    assert after[4][0][0] == before[4][0][0] + 1
