"""段落與索引狀態(design D3、D4):重切段、逐項目狀態、全域狀態、候選段落。

資料以階段 2 的夾具(vt_fixture)走匯入 API 建立;切段預期值依 1.2 的規則手算:
4 句各 300 字、target 500、overlap 1 → 句序 (0,1)、(1,2)、(2,3)。
"""

import os
from pathlib import Path

import numpy as np
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import Item, ItemIndex, Segment
from app.services.documents.recognition import active
from app.services.index import jobs, segments, state, vector_store
from app.services.index.vector_store import VectorRow
from tests.unit.recognition_helpers import add_pdf, mixed_pdf, scanned_pdf, set_page
from tests.unit.vt_fixture import aligned_cues, import_prefix, make_group, new_category

LINES = [chr(0x7532 + i) * 300 for i in range(4)]  # 甲、乙、丙、丁 各 300 字
MODEL = "gemini-embedding-2"


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    state.reset_caches()


async def make_item(
    client: AsyncClient, tmp_path: Path, prefix: str, category_id: int, *, timed: bool = True
) -> int:
    folder = tmp_path / "src"
    make_group(folder, prefix, lines=LINES, cues=aligned_cues(LINES) if timed else None)
    return await import_prefix(client, folder, prefix, category_id)


async def segment_item(item_id: int, *, verify: bool = False) -> str:
    async with async_session_factory() as db:
        return await segments.ensure_segments(db, item_id, verify_source=verify)


async def analyze() -> state.Analysis:
    async with async_session_factory() as db:
        return await state.analyze(db)


async def write_fresh_vectors(model: str = MODEL) -> None:
    analysis = await analyze()
    stale = [s for info in analysis.items.values() for s in info.segments]
    rows = [VectorRow(s.id, s.sha256) for s in stale]
    vector_store.write_replace(rows, np.ones((len(rows), 768), dtype=np.float32), model, 768)


async def test_resegment_follows_the_rules_and_records_the_version(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    assert await segment_item(item_id) == "changed"
    async with async_session_factory() as db:
        rows = list((await db.execute(select(Segment).order_by(Segment.seq))).scalars())
        index_row = await db.get(ItemIndex, item_id)
    assert [(r.sentence_from, r.sentence_to) for r in rows] == [(0, 1), (1, 2), (2, 3)]
    assert [(r.start_ms, r.end_ms) for r in rows] == [(0, 1800), (1000, 2800), (2000, 3800)]
    assert rows[0].text == LINES[0] + "\n" + LINES[1]
    assert index_row is not None and index_row.segmenter == "recording/1"
    assert await segment_item(item_id) == "unchanged"  # 指紋與版本沒變:不重切、段落 id 不變


async def test_item_without_time_mapping_has_sentence_ranges_but_no_time(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "講座", await new_category(client, "課程"), timed=False)
    await segment_item(item_id)
    async with async_session_factory() as db:
        rows = list((await db.execute(select(Segment))).scalars())
    assert len(rows) == 3
    assert all(r.start_ms is None and r.end_ms is None for r in rows)
    assert sorted((r.sentence_from, r.sentence_to) for r in rows) == [(0, 1), (1, 2), (2, 3)]


async def test_an_item_never_indexed_is_stale(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    assert (await analyze()).items[item_id].state == "stale"  # 沒有 item_index 列
    await segment_item(item_id)
    assert (await analyze()).items[item_id].state == "stale"  # 有段落但沒有向量


async def test_all_vectors_matching_means_ready_and_candidates(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category_id = await new_category(client, "會議")
    item_id = await make_item(client, tmp_path, "週會", category_id)
    await segment_item(item_id)
    await write_fresh_vectors()
    analysis = await analyze()
    assert analysis.items[item_id].state == "ready"
    assert analysis.global_state == "ok"
    ids = {s.id for s in analysis.items[item_id].segments}
    assert state.candidate_segment_ids(analysis, None) == ids
    assert state.candidate_segment_ids(analysis, {category_id}) == ids
    assert state.candidate_segment_ids(analysis, {category_id + 999}) == set()


async def test_moving_an_item_makes_it_stale_because_the_prefix_changed(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    meeting = await new_category(client, "會議")
    lecture = await new_category(client, "講座")
    item_id = await make_item(client, tmp_path, "週會", meeting)
    await segment_item(item_id)
    await write_fresh_vectors()
    assert (await analyze()).items[item_id].state == "ready"
    assert (await client.patch(f"/api/v1/items/{item_id}", json={"category_id": lecture})).status_code == 200
    moved = (await analyze()).items[item_id]
    assert moved.state == "stale"
    assert state.candidate_segment_ids(await analyze(), None) == set()


async def test_a_different_embedding_model_makes_everything_stale(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await segment_item(item_id)
    await write_fresh_vectors(model="some-old-model")
    analysis = await analyze()
    assert analysis.global_state == "model_changed"
    assert "some-old-model" in (analysis.global_reason or "")
    assert analysis.items[item_id].state == "stale"
    assert state.candidate_segment_ids(analysis, None) == set()


async def test_no_vector_files_is_missing_and_names_the_files(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await segment_item(item_id)
    analysis = await analyze()
    assert analysis.global_state == "missing"
    assert "vectors.npy" in (analysis.global_reason or "") and "vectors.json" in (analysis.global_reason or "")


async def test_no_items_and_no_vectors_is_just_ok(kb_dir: Path) -> None:
    assert (await analyze()).global_state == "ok"


async def test_a_deleted_source_txt_fails_the_item_with_the_file_name(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await segment_item(item_id)
    await write_fresh_vectors()
    assert await segment_item(item_id, verify=True) == "unchanged"
    os.remove(kb_dir / "會議" / "週會.polished.txt")
    assert await segment_item(item_id, verify=True) == "failed"
    failed = (await analyze()).items[item_id]
    assert failed.state == "failed"
    assert "週會.polished.txt" in (failed.reason or "")
    assert state.candidate_segment_ids(await analyze(), None) == set()


async def test_a_failed_item_recovers_when_the_file_is_back(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await segment_item(item_id)
    txt = kb_dir / "會議" / "週會.polished.txt"
    saved = txt.read_bytes()
    os.remove(txt)
    assert await segment_item(item_id, verify=True) == "failed"
    txt.write_bytes(saved)
    assert await segment_item(item_id, verify=True) == "unchanged"
    async with async_session_factory() as db:
        index_row = await db.get(ItemIndex, item_id)
        assert index_row is not None and index_row.error_code is None


async def test_queued_and_running_take_precedence(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    async with async_session_factory() as db:
        assert (await state.analyze(db, queued={item_id})).items[item_id].state == "queued"
        assert (await state.analyze(db, running={item_id})).items[item_id].state == "running"


async def test_changed_source_needs_a_resegment(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await segment_item(item_id)
    await write_fresh_vectors()
    async with async_session_factory() as db:
        item = await db.get(Item, item_id)
        assert item is not None
        for file in item.files:
            if file.role == "polished_txt":
                file.sha256 = "0" * 64
        await db.commit()
    changed = (await analyze()).items[item_id]
    assert changed.state == "stale" and not changed.usable
    assert state.candidate_segment_ids(await analyze(), None) == set()


async def test_a_pdf_in_recognition_counts_as_queued(client: AsyncClient, kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    active.add(stored.item_id)
    queued, running = jobs.queue_snapshot()
    async with async_session_factory() as db:
        analysis = await state.analyze(db, queued=queued, running=running)
    assert analysis.items[stored.item_id].state == "queued"


async def test_only_a_pdf_without_any_text_and_with_unfinished_pages_is_awaiting_text(
    client: AsyncClient, kb_dir: Path
) -> None:
    scanned = await add_pdf(kb_dir, scanned_pdf(2), "掃描")
    mixed = await add_pdf(kb_dir, mixed_pdf(), "混合")
    done = await add_pdf(kb_dir, scanned_pdf(1), "辨識完沒字")
    await set_page(done.item_id, 1, status="done", text="")
    async with async_session_factory() as db:
        for item_id in (scanned.item_id, mixed.item_id, done.item_id):
            await segments.ensure_segments(db, item_id)
        analysis = await state.analyze(db)
    assert [analysis.items[i].awaiting_text for i in (scanned.item_id, mixed.item_id, done.item_id)] == [
        True,
        False,
        False,
    ]
    assert analysis.items[scanned.item_id].state != "failed"
