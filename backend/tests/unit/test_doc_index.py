"""文件切段接上索引(design D7):假傳輸層、階段 3 的 `jobs.kick`/`wait_idle`。

預期值依規則手算:每頁一行 26 字的 PDF → 每頁一段;docx/md 依標題分節;txt 兩個短段落合成一段(遠小於 500 字)。
"""

import io
import os
from pathlib import Path

import pytest
from docx import Document
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import ItemIndex, Segment
from app.services.index import doc_segmenter, jobs, state
from tests.fakes.fake_transport import FakeTransport, hash_vector
from tests.unit.doc_helpers import ITEMS, STAMP_NS, import_doc, write_doc
from tests.unit.pdf_fixture import ascii_pdf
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
    assert (await _index_row(item_id)).segmenter == "pdf/2"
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
    monkeypatch.setattr(doc_segmenter, "PDF_SEGMENTER", "pdf/3")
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
