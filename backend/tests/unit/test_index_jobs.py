"""索引工作(design D6):背景切段與補算、重試、模型改了不自動算、預估、同時只有一個工作。

向量一律來自假傳輸層;資料以階段 2 的夾具匯入。預期值手算:
- 4 句各 300 字、target 500、overlap 1 → 3 段,每段 601 字(300 + 換行 1 + 300)。
- 嵌入文字 "title: 會議 / 週會 | text: " 前綴長 7 + 2 + 3 + 2 + 9 = 23 字 → 每段 624 字,3 段共 1872 字。
"""

import asyncio
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from httpx import AsyncClient

from app.database import async_session_factory
from app.models import ItemIndex
from app.services.documents.recognition import active
from app.services.documents.recognition import worker as recognition_worker
from app.services.index import jobs, state, vector_store
from app.services.index.vector_store import VectorSet
from tests.fakes.fake_ocr import FakeOcr, fake_pdf
from tests.fakes.fake_transport import FakeTransport, hash_vector
from tests.unit.recognition_helpers import TEXT_1, TEXT_2, add_pdf, mixed_pdf
from tests.unit.scan_fixture import build_pdf
from tests.unit.vt_fixture import aligned_cues, import_prefix, make_group, new_category

KEY = "k" * 35 + "WXYZ"
LINES_A = [chr(0x7532 + i) * 300 for i in range(4)]
LINES_B = [chr(0x4E59 + i) * 300 for i in range(4)]

pytestmark = pytest.mark.usefixtures("real_index_jobs")


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def set_key(client: AsyncClient) -> None:
    assert (await client.put("/api/v1/settings/key", json={"key": KEY})).status_code == 200


async def make_item(
    client: AsyncClient, tmp_path: Path, prefix: str, category_id: int, lines: list[str] = LINES_A
) -> int:
    folder = tmp_path / "src"
    make_group(folder, prefix, lines=lines, cues=aligned_cues(lines))
    return await import_prefix(client, folder, prefix, category_id)


async def index_status(client: AsyncClient) -> dict[str, Any]:
    return dict((await client.get("/api/v1/index/")).json())


def load_vectors() -> VectorSet:
    loaded = vector_store.load()
    assert isinstance(loaded, VectorSet), loaded
    return loaded


async def segment_ids_of(item_id: int) -> set[int]:
    async with async_session_factory() as db:
        analysis = await state.analyze(db)
    return {s.id for s in analysis.items[item_id].segments}


async def test_kick_builds_vectors_for_the_new_item(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    fake_transport.vector_fn = hash_vector
    await set_key(client)
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await jobs.wait_idle()
    vectors = load_vectors()
    assert len(vectors.rows) == 3
    assert {r.segment_id for r in vectors.rows} == await segment_ids_of(item_id)
    status = await index_status(client)
    assert status["items"] == [] and status["global"] == {"state": "ok", "reason": None}


async def test_a_second_item_leaves_the_first_items_rows_untouched(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    fake_transport.vector_fn = hash_vector
    await set_key(client)
    category_id = await new_category(client, "會議")
    first = await make_item(client, tmp_path, "週會", category_id)
    jobs.kick([first])
    await jobs.wait_idle()
    before = load_vectors()
    old = {r.segment_id: before.matrix[i].copy() for i, r in enumerate(before.rows)}
    fake_transport.embed_calls.clear()

    second = await make_item(client, tmp_path, "月會", category_id, LINES_B)
    jobs.kick([second])
    await jobs.wait_idle()
    after = load_vectors()
    assert len(after.rows) == 6
    for i, row in enumerate(after.rows):
        if row.segment_id in old:
            assert np.array_equal(after.matrix[i], old[row.segment_id])
    expected = [f"title: 會議 / 月會 | text: {LINES_B[a]}\n{LINES_B[b]}" for a, b in [(0, 1), (1, 2), (2, 3)]]
    assert fake_transport.embedded_texts == expected


async def test_a_renamed_embedding_model_is_not_recomputed_automatically(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    await set_key(client)
    category_id = await new_category(client, "會議")
    first = await make_item(client, tmp_path, "週會", category_id)
    jobs.kick([first])
    await jobs.wait_idle()
    await client.patch("/api/v1/settings/", json={"embedding_model": "other-embedding"})
    fake_transport.embed_calls.clear()
    second = await make_item(client, tmp_path, "月會", category_id, LINES_B)
    jobs.kick([second])
    await jobs.wait_idle()
    assert fake_transport.embed_calls == []
    status = await index_status(client)
    assert status["global"]["state"] == "model_changed"
    assert {i["item_id"] for i in status["items"]} == {first, second}


async def test_no_key_fails_the_item_and_builds_nothing(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await jobs.wait_idle()
    status = await index_status(client)
    [entry] = status["items"]
    assert entry["item_id"] == item_id and entry["state"] == "failed"
    assert "尚未設定 Gemini 金鑰" in entry["reason"]
    assert not (kb_dir / ".index").exists()
    assert fake_transport.total_calls == 0


async def test_two_network_failures_then_success(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    await set_key(client)
    fake_transport.embed_errors = [httpx.ConnectError("x"), httpx.ConnectError("x")]
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await jobs.wait_idle()
    assert len(fake_transport.embed_calls) == 3
    assert len(load_vectors().rows) == 3
    assert (await index_status(client))["items"] == []


async def test_three_network_failures_fail_the_item_and_keep_the_old_files(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch) -> None:
    await set_key(client)
    category_id = await new_category(client, "會議")
    first = await make_item(client, tmp_path, "週會", category_id)
    jobs.kick([first])
    await jobs.wait_idle()
    folder = kb_dir / ".index" / "vectors"
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    fake_transport.embed_calls.clear()
    with monkeypatch.context() as quiet:  # 匯入不要自動補算:錯誤要留給下面明確的 kick
        quiet.setattr(jobs, "kick", lambda item_ids: None)
        second = await make_item(client, tmp_path, "月會", category_id, LINES_B)
    fake_transport.embed_errors = [httpx.ConnectError("x")] * 3
    jobs.kick([second])
    await jobs.wait_idle()
    assert len(fake_transport.embed_calls) == 3
    status = await index_status(client)
    [entry] = status["items"]
    assert (entry["item_id"], entry["state"]) == (second, "failed")
    assert "連不上 Gemini" in entry["reason"]
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


async def test_estimate_counts_segments_chars_tokens_and_cost(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    body = (await client.post("/api/v1/index/estimate")).json()
    assert body["segments"] == 3
    assert body["chars"] == 1872
    assert body["tokens"] == 1872
    assert body["model"] == "gemini-embedding-2"
    assert body["cost_usd"] == pytest.approx(1872 * 0.20 / 1_000_000)
    assert fake_transport.total_calls == 0


async def test_estimate_cost_is_null_when_the_embedding_model_has_no_price(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    await client.patch("/api/v1/settings/", json={"embedding_model": "unpriced-embedding"})
    body = (await client.post("/api/v1/index/estimate")).json()
    assert body["segments"] == 3 and body["cost_usd"] is None


async def test_a_second_rebuild_while_running_is_refused(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    await set_key(client)
    gate = asyncio.Event()
    fake_transport.embed_gate = gate
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await asyncio.sleep(0.2)
    response = await client.post("/api/v1/index/rebuild")
    assert response.status_code == 409
    assert "進行中" in response.json()["detail"]
    status = await index_status(client)
    assert status["job"]["running"] is True
    gate.set()
    await jobs.wait_idle()
    assert len(load_vectors().rows) == 3


async def test_rebuild_after_a_model_rename_recomputes_everything(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> None:
    await set_key(client)
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await jobs.wait_idle()
    await client.patch("/api/v1/settings/", json={"embedding_model": "new-embedding"})
    assert (await index_status(client))["global"]["state"] == "model_changed"
    fake_transport.embed_calls.clear()
    response = await client.post("/api/v1/index/rebuild")
    assert response.status_code == 202
    await jobs.wait_idle()
    assert [c["model"] for c in fake_transport.embed_calls] == ["new-embedding"]
    assert len(fake_transport.embedded_texts) == 3
    meta = json.loads((kb_dir / ".index" / "vectors" / "vectors.json").read_text(encoding="utf-8"))
    assert meta["model"] == "new-embedding"
    status = await index_status(client)
    assert status["global"] == {"state": "ok", "reason": None} and status["items"] == []


async def test_estimate_only_counts_the_stale_item(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch) -> None:
    await set_key(client)
    meeting = await new_category(client, "會議")
    lecture = await new_category(client, "講座")
    ids = [await make_item(client, tmp_path, f"項目{i}", meeting, [f"第{i}項內容", "尾巴"]) for i in range(10)]
    jobs.kick(ids)
    await jobs.wait_idle()
    assert (await index_status(client))["items"] == []
    with monkeypatch.context() as quiet:  # 移動後不要自動補算,才看得到「過期」
        quiet.setattr(jobs, "kick", lambda item_ids: None)
        assert (await client.patch(f"/api/v1/items/{ids[3]}", json={"category_id": lecture})).status_code == 200
    body = (await client.post("/api/v1/index/estimate")).json()
    assert body["segments"] == 1  # 每項 2 句共 < 500 字 → 1 段;只有被移動的那一筆過期
    assert body["chars"] == 32  # "title: 講座 / 項目3 | text: " 24 字 + "第3項內容\n尾巴" 8 字
    assert os.path.isdir(kb_dir / "講座")


async def test_a_failed_vector_write_fails_the_item_with_a_write_reason(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_transport.vector_fn = hash_vector
    await set_key(client)

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise vector_store.VectorStoreError("寫入向量檔失敗:磁碟已滿")

    monkeypatch.setattr(vector_store, "write_replace", refuse)
    item_id = await make_item(client, tmp_path, "週會", await new_category(client, "會議"))
    jobs.kick([item_id])
    await jobs.wait_idle()
    [entry] = (await index_status(client))["items"]
    assert (entry["item_id"], entry["state"]) == (item_id, "failed")
    assert entry["reason"] and "寫入向量檔失敗" in entry["reason"]
    assert not (kb_dir / ".index" / "vectors").exists()


# --- PDF 辨識與索引的時機(pdf-ocr D5) ---


async def test_a_pdf_in_recognition_is_skipped_until_it_leaves(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport
) -> None:
    await set_key(client)
    recognising = await add_pdf(kb_dir, mixed_pdf(), "辨識中")
    other = await add_pdf(kb_dir, build_pdf([TEXT_1]), "別份")
    active.add(recognising.item_id)
    jobs.kick([recognising.item_id, other.item_id])
    await asyncio.wait_for(jobs.wait_idle(), 30)
    assert await segment_ids_of(recognising.item_id) == set()
    assert await segment_ids_of(other.item_id) != set()
    assert not jobs.is_running()  # 使用中不算索引工作在跑:重算仍可按
    assert recognising.item_id in jobs.queue_snapshot()[0]

    estimate = await jobs.estimate()
    assert estimate.segments == 0
    jobs.rebuild()
    await asyncio.wait_for(jobs.wait_idle(), 30)
    assert await segment_ids_of(recognising.item_id) == set()

    active.discard(recognising.item_id)
    jobs.kick([recognising.item_id])
    await asyncio.wait_for(jobs.wait_idle(), 30)
    assert await segment_ids_of(recognising.item_id) != set()


async def test_recognising_a_whole_document_embeds_once(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    await set_key(client)
    FakeOcr(monkeypatch)
    stored = await add_pdf(kb_dir, fake_pdf(3))
    recognition_worker.enqueue(stored.item_id)
    jobs.kick([stored.item_id])  # 匯入路由做的事
    await asyncio.wait_for(recognition_worker.wait_idle(), 30)
    await asyncio.wait_for(jobs.wait_idle(), 30)
    await recognition_worker.stop()
    assert len(fake_transport.embed_calls) == 1
    assert await segment_ids_of(stored.item_id) != set()


async def test_a_pdf_indexed_before_the_upgrade_costs_nothing(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport
) -> None:
    await set_key(client)
    stored = await add_pdf(kb_dir, build_pdf([TEXT_1, TEXT_2]), planned=False)  # 沒有任何頁資料 = 升級前
    jobs.kick([stored.item_id])
    await asyncio.wait_for(jobs.wait_idle(), 30)
    async with async_session_factory() as db:
        row = await db.get(ItemIndex, stored.item_id)
    assert row is not None
    assert row.source_sha256 == hashlib.sha256(f"doc|{hashlib.sha256(stored.data).hexdigest()}".encode()).hexdigest()
    fake_transport.embed_calls.clear()
    assert (await jobs.estimate()).segments == 0
    jobs.kick([stored.item_id])
    await asyncio.wait_for(jobs.wait_idle(), 30)
    assert fake_transport.embed_calls == []
    assert (await index_status(client))["items"] == []  # 只列有話要說的
