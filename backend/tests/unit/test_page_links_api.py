"""頁次連結端點與錯誤碼(page-links D8)。"""

import asyncio
import socket
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from app.database import async_session_factory
from app.models import DocPage, PdfDocument
from app.services.documents.recognition import active, plan
from tests.unit.doc_helpers import import_doc, write_doc
from tests.unit.page_links_helpers import (
    ITEMS,
    LINES,
    PLUS,
    by_second,
    marks,
    pdf,
    recording,
    tree_hashes,
)
from tests.unit.recognition_helpers import add_pdf, document, mixed_pdf, rows, scanned_pdf
from tests.unit.vt_fixture import new_category

pytestmark = pytest.mark.usefixtures("clean_db")

DOCUMENT_KEYS = {
    "document_id", "title", "page_count", "offset", "offset_manual", "offset_check", "recognizing",
    "other_recordings", "image_versions",
}  # fmt: skip
MARK_KEYS = {
    "id", "origin", "start_ms", "cue_index", "cue_text", "document_id", "document_chosen", "pdf_page",
    "printed_page", "page_chosen", "out_of_range", "check_reason",
}  # fmt: skip


async def test_an_unlinked_recording_is_empty_and_nothing_is_written(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    assert await rec.read() == {"documents": [], "ranges": [], "marks": []}
    a = await pdf(client, kb_dir, "甲")
    for item_id in (a.item_id, 999999):
        assert (await client.get(f"{ITEMS}{item_id}/page-links")).status_code == 404


async def test_the_answer_has_exactly_the_contract_fields(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙")
    await rec.link(a, b)
    body = await rec.range_from(1, 20, b)
    assert set(body) == {"documents", "ranges", "marks"}
    assert [set(d) for d in body["documents"]] == [DOCUMENT_KEYS, DOCUMENT_KEYS]
    assert set(body["ranges"][0]) == {"id", "document_id", "from_ms", "check_reason"}
    assert set(body["marks"][0]) == MARK_KEYS
    first = body["documents"][0]
    assert (first["title"], first["page_count"], len(first["image_versions"])) == ("甲", 50, 50)
    version = first["image_versions"][0]
    image = await client.get(f"{ITEMS}{a.item_id}/pages/1/image", params={"v": version})
    assert "immutable" in image.headers["cache-control"]


async def test_a_new_mark_edits_confirmation_and_deletion(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    lines = [*LINES, (50, "翻到41頁,44頁,對不起"), (60, "看85頁")]
    rec = await recording(client, tmp_path, lines=lines)
    a = await pdf(client, kb_dir, "甲", PLUS)
    body = await rec.link(a)
    corrected, outside = by_second(body, 50), by_second(body, 60)
    assert (corrected["printed_page"], corrected["check_reason"]) == (44, "corrected")
    assert (outside["pdf_page"], outside["out_of_range"], outside["check_reason"]) == (87, True, None)
    body = await rec.patch(corrected["id"], confirmed=True)
    assert by_second(body, 50)["check_reason"] is None

    response = await rec.add(2, 30, a, 14)
    assert response.status_code == 200, response.text
    added = by_second(response.json(), 30)
    assert (added["origin"], added["cue_index"], added["cue_text"]) == ("manual", 2, "下課前整理重點")
    assert (added["printed_page"], added["pdf_page"], added["page_chosen"]) == (12, 14, True)

    first = by_second(body, 10)
    fixed = by_second(await rec.patch(first["id"], pdf_page=33), 10)
    assert (fixed["pdf_page"], fixed["printed_page"], fixed["page_chosen"], fixed["document_chosen"]) == (33, 31, True, True)
    back = by_second(await rec.patch(first["id"], pdf_page=32), 10)  # 和自動相同 → 恢復自動
    assert (back["page_chosen"], back["document_chosen"], back["printed_page"]) == (False, False, 30)

    body = await rec.delete(first["id"])
    assert 10 not in [m[0] for m in marks(body)]
    assert (await client.delete(f"{rec.url}/marks/{first['id']}")).status_code == 404
    assert (await client.patch(f"{rec.url}/marks/{first['id']}", json={"confirmed": True})).status_code == 404


async def test_choosing_another_document_keeps_the_printed_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", -3)
    body = await rec.link(a, b)
    first = by_second(body, 10)
    await rec.patch(first["id"], pdf_page=33)  # 印刷 31
    chosen = by_second(await rec.patch(first["id"], document_id=b.item_id), 10)
    assert (chosen["document_id"], chosen["printed_page"], chosen["pdf_page"]) == (b.item_id, 31, 28)
    plain = by_second(await rec.patch(by_second(body, 20)["id"], document_id=a.item_id), 20)
    assert plain["document_chosen"] is False  # 和主講義相同:不記


async def test_error_codes(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    rec = await recording(client, tmp_path)
    silent = await recording(client, tmp_path, "沒時間", lines=None)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙")
    category = await new_category(client, "文件")
    write_doc(tmp_path / "docs", "n.md", "甲乙丙".encode())
    note = await import_doc(client, tmp_path / "docs", "n.md", category)
    broken = await add_pdf(kb_dir, scanned_pdf(2), "壞", planned=False)
    broken.path.write_bytes(b"not a pdf")
    missing = await add_pdf(kb_dir, scanned_pdf(1), "不見", planned=True)
    missing.path.unlink()

    async def link(url: str, *ids: int) -> tuple[int, str]:
        response = await client.post(f"{url}/documents", json={"document_ids": list(ids)})
        return response.status_code, str(response.json().get("detail"))

    assert (await link(silent.url, a.item_id))[0] == 409
    assert (await link(rec.url, note))[0] == 409
    assert (await link(rec.url, 999999))[0] == 404
    assert (await link(f"{ITEMS}{a.item_id}/page-links", b.item_id))[0] == 404
    assert (await link(rec.url, a.item_id, a.item_id))[0] == 409
    for bad in (broken, missing):
        assert (await link(rec.url, a.item_id, bad.item_id))[0] == 409
    assert await rec.read() == {"documents": [], "ranges": [], "marks": []}  # 一份失敗整個不做

    await rec.link(a)
    assert (await link(rec.url, a.item_id))[0] == 409
    assert (await client.delete(f"{rec.url}/documents/{b.item_id}")).status_code == 404
    order = await client.put(f"{rec.url}/documents", json={"document_ids": [a.item_id, b.item_id]})
    assert order.status_code == 409

    assert (await rec.add(9, 30, a, 1)).status_code == 409
    assert (await rec.add(2, 31, a, 1)).status_code == 409
    assert (await rec.add(2, 30, b, 1)).status_code == 404
    for page in (0, 51):
        response = await rec.add(2, 30, a, page)
        assert (response.status_code, response.json()["detail"]) == (422, "這份 PDF 共 50 頁")
    mark = (await rec.read())["marks"][0]["id"]
    assert (await client.patch(f"{rec.url}/marks/{mark}", json={"pdf_page": 51})).status_code == 422
    assert (await client.patch(f"{rec.url}/marks/999999", json={})).status_code == 404
    stale = {"cue_index": 2, "start_ms": 31000, "document_id": a.item_id}
    assert (await client.post(f"{rec.url}/ranges", json=stale)).status_code == 409
    for method in ("patch", "delete"):
        assert (await client.request(method, f"{rec.url}/ranges/999999", json={})).status_code == 404
    assert (await client.get(f"{ITEMS}999999/linked-recordings")).status_code == 404


async def test_linked_recordings_counts_them(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    a = await pdf(client, kb_dir, "甲")
    url = f"{ITEMS}{a.item_id}/linked-recordings"
    assert (await client.get(url)).json() == {"count": 0}
    for name in ("一", "二"):
        await (await recording(client, tmp_path, name)).link(a)
    assert (await client.get(url)).json() == {"count": 2}


async def test_linking_works_without_a_component_and_waiting_is_not_recognizing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await add_pdf(kb_dir, mixed_pdf(), "升級前", planned=False)
    body = await rec.link(a)
    found = body["documents"][0]
    assert (found["page_count"], found["offset"], found["recognizing"]) == (5, None, False)
    assert [r.status for r in await rows(a.item_id)] == ["done", "done", "pending", "done", "pending"]
    assert (await document(a.item_id)).page_count == 5
    assert len(body["marks"]) == 3


async def test_recognizing_is_true_while_the_pdf_is_queued(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲")
    await rec.link(a)
    monkeypatch.setattr(active, "snapshot", lambda: {a.item_id})
    assert (await rec.read())["documents"][0]["recognizing"] is True


async def test_a_correction_saved_while_the_plan_is_computed_survives(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a = await add_pdf(kb_dir, mixed_pdf(), "升級前", planned=False)
    real, started, release = plan.plan_pages, asyncio.Event(), asyncio.Event()

    async def slow(data: bytes) -> plan.Plan:
        if not started.is_set():
            started.set()
            await release.wait()
        return await real(data)

    monkeypatch.setattr(plan, "plan_pages", slow)
    linking = asyncio.create_task(rec.link(a))
    await asyncio.wait_for(started.wait(), 30)
    saved = await asyncio.wait_for(client.put(f"{ITEMS}{a.item_id}/pages/3", json={"text": "自己打的字"}), 10)
    assert saved.status_code == 204
    release.set()
    await asyncio.wait_for(linking, 30)
    assert [(r.pdf_page, r.text) for r in await rows(a.item_id) if r.edited] == [(3, "自己打的字")]


async def test_a_link_made_while_the_plan_is_computed_is_not_made_twice(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a = await add_pdf(kb_dir, mixed_pdf(), "升級前", planned=False)
    real, started, release = plan.plan_pages, asyncio.Event(), asyncio.Event()

    async def slow(data: bytes) -> plan.Plan:
        if not started.is_set():
            started.set()
            await release.wait()
        return await real(data)

    monkeypatch.setattr(plan, "plan_pages", slow)
    body = {"document_ids": [a.item_id]}
    first = asyncio.create_task(client.post(f"{rec.url}/documents", json=body))
    await asyncio.wait_for(started.wait(), 30)
    second = await asyncio.wait_for(client.post(f"{rec.url}/documents", json=body), 30)
    release.set()
    assert (second.status_code, (await asyncio.wait_for(first, 30)).status_code) == (200, 409)


async def test_an_upgraded_pdf_gets_its_plan_when_the_offset_is_set(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    a = await add_pdf(kb_dir, mixed_pdf(), "升級前", planned=False)
    response = await client.put(f"{ITEMS}{a.item_id}/page-offset", json={"offset": PLUS})
    assert response.status_code == 204, response.text
    found = await document(a.item_id)
    assert (found.page_count, found.page_offset, found.page_offset_manual) == (5, PLUS, True)
    async with async_session_factory() as db:
        await db.execute(delete(DocPage))
        await db.execute(delete(PdfDocument))
        await db.commit()


def _refuse(*args: object, **kwargs: object) -> None:
    raise AssertionError("頁次連結不可連線")


async def test_linking_and_reparsing_need_no_network_and_write_no_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙")
    await rec.update([*LINES, (50, "最後看45頁")])
    before = tree_hashes(kb_dir)
    with monkeypatch.context() as blocked:
        blocked.setattr(socket.socket, "connect", _refuse)
        with pytest.raises(AssertionError, match="不可連線"):  # 對照:這個封鎖擋得到真的連線
            socket.socket().connect(("127.0.0.1", 9))
        body = await rec.link(a, b)
        await rec.patch(body["marks"][0]["id"], pdf_page=5)
        await rec.range_from(1, 20, b)
        await rec.order(b, a)
        await client.put(f"{ITEMS}{a.item_id}/page-offset", json={"offset": -3})
        await rec.unlink(a)
    assert tree_hashes(kb_dir) == before
