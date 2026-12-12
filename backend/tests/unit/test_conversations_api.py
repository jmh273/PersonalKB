"""對話端點(服務直接寫入,不經 Gemini)。"""

from collections.abc import AsyncIterator
from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from app.database import async_session_factory
from app.models import Category, Conversation, Item
from app.services.qa import conversations as svc

BASE = "/api/v1/conversations/"


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> AsyncIterator[None]:
    async def purge() -> None:
        async with async_session_factory() as db:
            await db.execute(delete(Conversation))
            await db.commit()

    await purge()
    yield
    await purge()


def source(code: int, item_id: int | None, title: str = "週會") -> svc.SourceData:
    return svc.SourceData(
        code=code,
        item_id=item_id,
        title=title,
        category_name="會議",
        kind="document",
        doc_type="pdf",
        timed=False,
        start_ms=None,
        end_ms=None,
        page=3,
        heading_path=["第一章", "預算"],
        line_from=None,
        line_to=None,
        excerpt="預算審查在週三",
    )


def turn(question: str, sources: list[svc.SourceData] | None = None) -> svc.TurnData:
    return svc.TurnData(
        question=question,
        standalone_question="改寫後的" + question,
        rewrite_fallback=False,
        category_ids=[1, 2],
        category_names=["會議", "講座"],
        status="answered",
        answer="回答[S1]",
        reason=None,
        excluded_items=1,
        cost_usd=0.5,
        sources=sources or [],
    )


async def real_item() -> int:
    async with async_session_factory() as db:
        category = Category(name="會議", name_key="會議")
        db.add(category)
        await db.flush()
        item = Item(kind="recording", category_id=category.id, title="週會", title_key="週會")
        db.add(item)
        await db.commit()
        return item.id


async def seed(question: str, sources: list[svc.SourceData] | None = None, when: datetime | None = None) -> int:
    async with async_session_factory() as db:
        conversation, _ = await svc.append_turn(db, None, turn(question, sources), now=when)
        return conversation.id


async def test_list_returns_summaries_newest_first_with_turn_count(client: AsyncClient) -> None:
    older = await seed("舊的", when=datetime(2026, 1, 1))
    await seed("新的", when=datetime(2026, 2, 1))
    async with async_session_factory() as db:
        await svc.append_turn(db, older, turn("再問"), now=datetime(2026, 1, 2))
    body = (await client.get(BASE)).json()
    assert [c["title"] for c in body] == ["新的", "舊的"]
    assert [c["turn_count"] for c in body] == [1, 2]
    assert set(body[0]) == {"id", "title", "created_at", "updated_at", "turn_count"}
    assert body[0]["created_at"].endswith(("Z", "+00:00"))
    assert [c["title"] for c in (await client.get(BASE, params={"q": "舊"})).json()] == ["舊的"]


async def test_read_returns_turns_in_seq_order_with_full_source_fields(client: AsyncClient) -> None:
    item_id = await real_item()
    cid = await seed("第一題", [source(1, item_id), source(2, None, "已刪的項目")])
    async with async_session_factory() as db:
        await svc.append_turn(db, cid, turn("第二題"))
    body = (await client.get(f"{BASE}{cid}")).json()
    assert [t["seq"] for t in body["turns"]] == [1, 2]
    first = body["turns"][0]
    assert first["question"] == "第一題" and first["standalone_question"] == "改寫後的第一題"
    assert first["category_ids"] == [1, 2] and first["category_names"] == ["會議", "講座"]
    assert first["cost_usd"] == 0.5 and first["excluded_items"] == 1 and first["rewrite_fallback"] is False
    assert first["created_at"].endswith(("Z", "+00:00"))
    live, gone = first["sources"]
    assert set(live) == {
        "code", "item_id", "title", "category_name", "timed", "start_ms", "end_ms", "excerpt",
        "kind", "doc_type", "page", "heading_path", "line_from", "line_to", "available",
    }  # fmt: skip
    assert live["available"] is True and live["item_id"] == item_id
    assert live["page"] == 3 and live["heading_path"] == ["第一章", "預算"] and live["doc_type"] == "pdf"
    assert gone["available"] is False and gone["item_id"] is None and gone["title"] == "已刪的項目"


async def test_rename_ok_and_422_reasons(client: AsyncClient) -> None:
    cid = await seed("原題")
    ok = await client.patch(f"{BASE}{cid}", json={"title": " 新名字 "})
    assert ok.status_code == 200 and ok.json()["title"] == "新名字" and ok.json()["turn_count"] == 1
    blank = await client.patch(f"{BASE}{cid}", json={"title": "   "})
    assert blank.status_code == 422 and blank.json()["detail"] == "標題不可為空"
    long = await client.patch(f"{BASE}{cid}", json={"title": "字" * 101})
    assert long.status_code == 422 and long.json()["detail"] == "標題最多 100 字"
    assert (await client.get(f"{BASE}{cid}")).json()["title"] == "新名字"


async def test_delete_returns_204_then_404(client: AsyncClient) -> None:
    cid = await seed("要刪")
    assert (await client.delete(f"{BASE}{cid}")).status_code == 204
    gone = await client.get(f"{BASE}{cid}")
    assert gone.status_code == 404 and gone.json()["detail"] == "找不到這段對話"


@pytest.mark.parametrize("method", ["get", "delete"])
async def test_missing_id_is_404(client: AsyncClient, method: str) -> None:
    response = await getattr(client, method)(f"{BASE}999999")
    assert response.status_code == 404 and response.json()["detail"] == "找不到這段對話"


async def test_missing_id_patch_is_404(client: AsyncClient) -> None:
    response = await client.patch(f"{BASE}999999", json={"title": "x"})
    assert response.status_code == 404 and response.json()["detail"] == "找不到這段對話"
