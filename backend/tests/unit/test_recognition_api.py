"""辨識與修正端點(pdf-ocr D6~D8)。對外的字面值(狀態名、原因文字、狀態碼)與前端是同一份契約,照字面寫。"""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.services.documents import pdf_render
from app.services.documents.recognition import worker
from app.services.index import jobs
from tests.fakes.fake_ocr import FakeOcr, fake_pdf, page_spec
from tests.unit.recognition_helpers import add_pdf, document, mixed_pdf, rows, set_page
from tests.unit.scan_fixture import TextPage, build_pdf

API = "/api/v1"


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> AsyncIterator[None]:
    yield
    await worker.stop()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOcr:
    return FakeOcr(monkeypatch)


@pytest.fixture
def kicks(monkeypatch: pytest.MonkeyPatch) -> list[list[int]]:
    seen: list[list[int]] = []
    monkeypatch.setattr(jobs, "kick", lambda ids: seen.append(sorted(ids)))
    return seen


async def _idle() -> None:
    await asyncio.wait_for(worker.wait_idle(), 30)


async def _status(client: AsyncClient) -> dict[str, Any]:
    response = await client.get(f"{API}/recognition/")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def _page(client: AsyncClient, item_id: int, page: int) -> dict[str, Any]:
    response = await client.get(f"{API}/items/{item_id}/pages/{page}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# --- 狀態端點 ---


async def test_nothing_to_say_lists_nothing(client: AsyncClient, kb_dir: Path, fake: FakeOcr) -> None:
    await add_pdf(kb_dir, build_pdf([TextPage(("預算審查會議紀錄在週三舉行",))]))
    assert await _status(client) == {"component_ready": True, "items": []}


@pytest.mark.parametrize(
    ("code", "reason", "needs"),
    [
        ("not_installed", "需要辨識元件", True),
        ("incompatible", "需要更新辨識元件", True),
        ("broken", "需要重新下載辨識元件", True),
        ("unsupported", "這個環境不能辨識掃描頁", False),
    ],
)
async def test_waiting_says_why(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, code: str, reason: str, needs: bool
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    fake.uninstall(code)
    assert await _status(client) == {
        "component_ready": False,
        "items": [
            {
                "item_id": stored.item_id,
                "state": "waiting",
                "done": 0,
                "total": 2,
                "reason": reason,
                "needs_component": needs,
            }
        ],
    }


async def test_queued_running_and_progress(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    first = await add_pdf(kb_dir, fake_pdf(2), "甲")
    second = await add_pdf(kb_dir, fake_pdf(1), "乙")
    gate = fake.stall(2)
    worker.enqueue(first.item_id)
    worker.enqueue(second.item_id)
    await asyncio.wait_for(fake.started[2].wait(), 30)
    found = (await _status(client))["items"]
    assert [(i["item_id"], i["state"], i["done"], i["total"], i["reason"]) for i in found] == [
        (first.item_id, "running", 1, 2, None),
        (second.item_id, "queued", 0, 1, None),
    ]
    gate.set()
    await _idle()
    assert (await _status(client))["items"] == []


async def test_failed_pages_are_listed_with_the_full_sentence(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(9))
    for number in (3, 9):
        await set_page(stored.item_id, number, status="failed", error_message="辨識逾時")
    for number in (1, 2, 4, 5, 6, 7, 8):
        await set_page(stored.item_id, number, status="done", text="字")
    (item,) = (await _status(client))["items"]
    assert (item["state"], item["reason"], item["done"], item["total"]) == ("failed", "辨識失敗:第 3、9 頁", 9, 9)


async def test_stopped_reasons(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    fake.always = {1: "start_failed"}
    worker.enqueue(stored.item_id)
    await _idle()
    (item,) = (await _status(client))["items"]
    assert (item["state"], item["reason"], item["needs_component"]) == ("stopped", "辨識元件無法啟動", False)

    fake.always = {}
    other = await add_pdf(kb_dir, fake_pdf(2), "乙")
    other.path.write_bytes(fake_pdf(3))
    assert (await client.put(f"{API}/items/{other.item_id}/recognition", json={"scope": "failed"})).status_code == 202
    await _idle()
    (item,) = (await _status(client))["items"]
    assert (item["item_id"], item["state"]) == (other.item_id, "stopped")
    assert item["reason"] == "知識庫內的檔案已被更換,請重新匯入或更新"


# --- 單頁 ---


async def test_page_states_and_reason_without_the_prefix(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr
) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    item_id = stored.item_id
    first = await _page(client, item_id, 1)
    assert first == {
        "page": 1,
        "page_count": 5,
        "state": "ok",
        "text": "第一頁第一行預算審查會議紀錄\n第一頁第二行預算審查會議紀錄",
        "edited": False,
        "rotation": 0,
        "image_version": first["image_version"],
        "reason": None,
    }
    assert (await _page(client, item_id, 3))["state"] == "pending"
    await set_page(item_id, 3, status="rendering")
    assert (await _page(client, item_id, 3))["state"] == "pending"
    await set_page(item_id, 3, status="failed", error_message="辨識逾時")
    third = await _page(client, item_id, 3)
    assert (third["state"], third["reason"]) == ("failed", "辨識逾時")
    await set_page(item_id, 3, status="done", text="")
    assert (await _page(client, item_id, 3))["state"] == "no_text"
    await set_page(item_id, 3, source="blank", text=None)
    assert (await _page(client, item_id, 3))["state"] == "blank"


async def test_missing_pages_and_items_are_404(client: AsyncClient, kb_dir: Path, fake: FakeOcr) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    for url in (f"{API}/items/{stored.item_id}/pages/3", f"{API}/items/{stored.item_id}/pages/0/image"):
        response = await client.get(url)
        assert (response.status_code, response.json()["detail"]) == (404, "這份 PDF 共 2 頁")
    assert (await client.get(f"{API}/items/999999/pages/1")).status_code == 404
    assert (await client.put(f"{API}/items/999999/pages/1", json={"text": "字"})).status_code == 404


async def test_image_is_cached_forever_only_for_the_current_version(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    version = (await _page(client, stored.item_id, 1))["image_version"]
    url = f"{API}/items/{stored.item_id}/pages/1/image"
    current = await client.get(url, params={"v": str(version)})
    assert current.status_code == 200 and current.headers["content-type"] == "image/jpeg"
    assert current.content[:2] == b"\xff\xd8"
    assert current.headers["cache-control"] == "private, max-age=31536000, immutable"
    for params in ({}, {"v": "舊的"}):
        assert (await client.get(url, params=params)).headers["cache-control"] == "no-store"
    await set_page(stored.item_id, 1, rotation=90, rotation_manual=True)
    turned = await client.get(url, params={"v": str(version)})
    assert turned.headers["cache-control"] == "no-store" and turned.content != current.content


async def test_saving_stores_the_text_and_triggers_the_index_once(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    fake.uninstall()
    url = f"{API}/items/{stored.item_id}/pages/1"
    response = await client.put(url, json={"text": "第一行\r\n\r\n第二\x00行  \n\n"})
    assert response.status_code == 204
    page = await _page(client, stored.item_id, 1)
    assert (page["text"], page["edited"], page["state"]) == ("第一行\n\n第二行", True, "ok")
    assert kicks == [[stored.item_id]]
    before = (await rows(stored.item_id))[0].revision
    assert (await client.put(url, json={"text": "第一行\n\n第二行\n"})).status_code == 204
    assert kicks == [[stored.item_id]] and (await rows(stored.item_id))[0].revision == before


async def test_text_over_the_limit_is_422_with_a_string_detail(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    url = f"{API}/items/{stored.item_id}/pages/1"
    response = await client.put(url, json={"text": "字" * 200_001})
    assert (response.status_code, response.json()["detail"]) == (422, "文字太長,最多 200,000 字")
    assert (await client.put(url, json={"text": "字" * 200_000})).status_code == 204


async def test_rotation_redoes_scanned_pages_but_not_edited_or_text_pages(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    await set_page(stored.item_id, 3, status="done", text="舊的")
    await set_page(stored.item_id, 5, status="done", text="改過", edited=True)
    fake.uninstall()
    for number in (1, 3, 5):
        url = f"{API}/items/{stored.item_id}/pages/{number}/rotation"
        assert (await client.put(url, json={"rotation": 90})).status_code == 204
    found = {r.pdf_page: r for r in await rows(stored.item_id)}
    assert [(found[n].rotation, found[n].rotation_manual, found[n].status) for n in (1, 3, 5)] == [
        (90, True, "done"),
        (90, True, "pending"),
        (90, True, "done"),
    ]
    assert found[3].text == "舊的" and found[5].text == "改過"
    bad = await client.put(f"{API}/items/{stored.item_id}/pages/1/rotation", json={"rotation": 45})
    assert bad.status_code == 422


async def test_recognising_one_page_keeps_the_old_text_and_asks_before_overwriting(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    url = f"{API}/items/{stored.item_id}/pages/1/recognition"
    await set_page(stored.item_id, 1, text="改過", edited=True)
    refused = await client.put(url, json={})
    assert refused.status_code == 409 and "修正的文字" in refused.json()["detail"]
    fake.uninstall()
    refused = await client.put(url, json={"overwrite_edited": True})
    assert (refused.status_code, refused.json()["detail"]) == (409, "需要辨識元件")
    assert (await rows(stored.item_id))[0].edited is True
    fake.install()
    gate = fake.stall(1)
    assert (await client.put(url, json={"overwrite_edited": True})).status_code == 202
    await asyncio.wait_for(fake.started[1].wait(), 30)
    assert (await _page(client, stored.item_id, 1))["text"] == "改過"
    gate.set()
    await _idle()
    first = (await rows(stored.item_id))[0]
    assert (first.source, first.status, first.edited) == ("ocr", "done", False)


async def test_recognising_the_whole_document_keeps_edits_and_manual_rotation(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    item_id = stored.item_id
    await set_page(item_id, 1, source="ocr", status="done", text="先前單頁辨識")
    await set_page(item_id, 3, status="done", text="改過", edited=True)
    await set_page(item_id, 5, status="done", text="舊結果", rotation=90, rotation_manual=True)
    url = f"{API}/items/{item_id}/recognition"
    fake.uninstall()
    refused = await client.put(url, json={"scope": "all"})
    assert (refused.status_code, refused.json()["detail"]) == (409, "需要辨識元件")
    fake.install()
    fake.stall(5)
    assert (await client.put(url, json={"scope": "all"})).status_code == 202
    found = {r.pdf_page: r for r in await rows(item_id)}
    assert (found[1].source, found[1].status, found[1].text) == ("text", "done", None)
    assert (found[3].text, found[3].edited) == ("改過", True)
    assert (found[5].text, found[5].rotation, found[5].status != "done") == ("舊結果", 90, True)


async def test_retrying_failed_pages_works_without_a_component(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(2))
    await set_page(stored.item_id, 1, status="done", text="字")
    await set_page(stored.item_id, 2, status="failed", error_code="timeout", error_message="辨識逾時")
    fake.uninstall()
    response = await client.put(f"{API}/items/{stored.item_id}/recognition", json={"scope": "failed"})
    assert response.status_code == 202
    second = (await rows(stored.item_id))[1]
    assert (second.status, second.error_message) == ("pending", None)
    assert (await _status(client))["items"][0]["state"] == "waiting"


async def test_reading_never_plans_but_the_first_write_does(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    data = build_pdf([TextPage(("預算審查會議紀錄在週三舉行",)), page_spec(2)])
    stored = await add_pdf(kb_dir, data, planned=False)
    assert (await _page(client, stored.item_id, 2))["state"] == "no_text"
    assert (await client.get(f"{API}/items/{stored.item_id}/pages/1/image")).status_code == 200
    assert await rows(stored.item_id) == []
    assert (await client.put(f"{API}/items/{stored.item_id}/pages/1", json={"text": "新的"})).status_code == 204
    await _idle()
    assert [r.pdf_page for r in await rows(stored.item_id)] == [1, 2]
    assert fake.pages() == [2]
    assert (await document(stored.item_id)).page_count == 2


# --- ItemRead、更新預檢 ---


async def test_items_report_how_many_pages_were_edited(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(3))
    fake.uninstall()
    assert (await client.get(f"{API}/items/{stored.item_id}")).json()["edited_pages"] == 0
    await client.put(f"{API}/items/{stored.item_id}/pages/2", json={"text": "改"})
    assert (await client.get(f"{API}/items/{stored.item_id}")).json()["edited_pages"] == 1
    listed = (await client.get(f"{API}/items/")).json()
    assert [i["edited_pages"] for i in listed] == [1]


# --- 待辨識或失敗的頁儲存空白 = 確認這一頁沒有文字 ---


@pytest.mark.parametrize("state", ["pending", "rendering", "failed"])
async def test_saving_blank_on_an_unfinished_page_confirms_it_has_no_text(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]], state: str
) -> None:
    fake.uninstall()
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, status=state)
    response = await client.put(f"{API}/items/{stored.item_id}/pages/1", json={"text": "  \n"})
    assert response.status_code == 204
    (row,) = await rows(stored.item_id)
    assert (row.status, row.text, row.edited) == ("done", "", True)
    assert (await _status(client))["items"] == []
    assert kicks == [[stored.item_id]]


async def test_saving_the_same_text_on_a_failed_page_still_writes_nothing(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, status="failed", text="舊結果")
    assert (await client.put(f"{API}/items/{stored.item_id}/pages/1", json={"text": "舊結果"})).status_code == 204
    (row,) = await rows(stored.item_id)
    assert (row.status, row.edited) == ("failed", False)
    assert kicks == []


async def test_saving_blank_on_a_finished_blank_page_writes_nothing(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    await set_page(stored.item_id, 1, status="done", text="")
    assert (await client.put(f"{API}/items/{stored.item_id}/pages/1", json={"text": ""})).status_code == 204
    (row,) = await rows(stored.item_id)
    assert row.edited is False and kicks == []


# --- 邊界輸入 ---


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("GET", "", None),
        ("GET", "/image", None),
        ("PUT", "", {"text": "字"}),
        ("PUT", "/rotation", {"rotation": 90}),
        ("PUT", "/recognition", {"overwrite_edited": False}),
    ],
)
async def test_an_enormous_page_number_is_just_out_of_range(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, method: str, suffix: str, body: dict[str, Any] | None
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    url = f"{API}/items/{stored.item_id}/pages/{10**25}{suffix}"
    response = await client.request(method, url, json=body)
    assert (response.status_code, response.json()["detail"]) == (404, "這份 PDF 共 1 頁")


async def test_a_lone_surrogate_is_dropped_from_the_saved_text(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, kicks: list[list[int]]
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    response = await client.put(
        f"{API}/items/{stored.item_id}/pages/1",
        content=b'{"text":"\\ud800\\u7532\\udfff"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 204
    assert (await rows(stored.item_id))[0].text == "甲"


async def test_a_page_that_cannot_be_rendered_is_a_409(
    client: AsyncClient, kb_dir: Path, fake: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))

    async def broken(*args: object) -> object:
        raise pdf_render.RenderError

    monkeypatch.setattr(pdf_render, "render_page", broken)
    response = await client.get(f"{API}/items/{stored.item_id}/pages/1/image")
    assert (response.status_code, response.json()["detail"]) == (409, "這一頁無法轉成圖片")
