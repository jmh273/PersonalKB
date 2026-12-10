"""設定 API:金鑰加密保存、模型、單價表、改價不改歷史(假傳輸層,不打真 API)。"""

import base64
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.config import settings as app_config
from app.database import async_session_factory
from app.db_snapshots import snapshot_source_path
from app.llm.deps import get_gateway
from app.llm.errors import LlmError
from app.llm.transport import TransportUsage
from app.models import LlmUsage
from app.services import settings as settings_service
from tests.fakes.fake_transport import FakeTransport

KEY = "k" * 35 + "WXYZ"
ANSWER = json.dumps({"found": True, "answer": "週三審查[S1]"})


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def _db_bytes() -> bytes:
    path = snapshot_source_path(app_config.DATABASE_URL)
    assert path is not None
    data = path.read_bytes()
    for suffix in ("-wal", "-shm"):
        extra = Path(str(path) + suffix)
        if extra.exists():
            data += extra.read_bytes()
    return data


async def test_defaults(client: AsyncClient) -> None:
    body = (await client.get("/api/v1/settings/")).json()
    assert body["key"] == {"state": "unset", "last4": None}
    assert body["text_model"] == "gemini-3.5-flash"
    assert body["embedding_model"] == "gemini-embedding-2"
    assert body["prices"] == [
        {"model": "gemini-3.5-flash", "input": 1.5, "output": 9.0, "checked_on": "2026-12-10", "stale": body["prices"][0]["stale"]},
        {"model": "gemini-embedding-2", "input": 0.2, "output": None, "checked_on": "2026-12-10", "stale": body["prices"][1]["stale"]},
    ]  # fmt: skip
    assert body["kb_dir"]["source"] in {"default", "env"}


async def test_saved_key_shows_state_and_last4_but_never_the_key(client: AsyncClient) -> None:
    response = await client.put("/api/v1/settings/key", json={"key": KEY})
    assert response.status_code == 200
    assert response.json()["key"] == {"state": "set", "last4": "WXYZ"}
    assert KEY not in response.text
    assert KEY not in (await client.get("/api/v1/settings/")).text


async def test_database_file_never_contains_the_plaintext_key(client: AsyncClient) -> None:
    async with async_session_factory() as db:  # 對照組:證明下面讀的就是寫入的那個檔
        await settings_service.put_json(db, "probe", "PLAINPROBE-12345")
        await db.commit()
    await client.put("/api/v1/settings/key", json={"key": KEY})
    data = _db_bytes()
    assert b"PLAINPROBE-12345" in data
    assert KEY.encode("ascii") not in data
    assert KEY.encode("utf-16-le") not in data
    assert b"k" * 20 not in data


async def test_short_key_is_rejected(client: AsyncClient) -> None:
    response = await client.put("/api/v1/settings/key", json={"key": "k" * 10})
    assert response.status_code == 400
    assert "長度不足" in response.json()["detail"]


async def test_whitespace_around_the_key_is_trimmed(client: AsyncClient) -> None:
    response = await client.put("/api/v1/settings/key", json={"key": "  " + KEY + "\n"})
    assert response.json()["key"] == {"state": "set", "last4": "WXYZ"}


async def test_deleting_the_key(client: AsyncClient) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    response = await client.delete("/api/v1/settings/key")
    assert response.json()["key"] == {"state": "unset", "last4": None}


async def test_unreadable_key_is_reported_and_the_gateway_refuses(
    client: AsyncClient, fake_transport: FakeTransport
) -> None:
    async with async_session_factory() as db:
        await settings_service.put_json(db, "gemini_api_key", {"dpapi": base64.b64encode(b"garbage").decode()})
        await db.commit()
    assert (await client.get("/api/v1/settings/")).json()["key"] == {"state": "unreadable", "last4": None}
    with pytest.raises(LlmError) as caught:
        await get_gateway().embed("index_embedding", ["甲"])
    assert caught.value.code == "key_unreadable"
    assert "無法在這個 Windows 帳戶解開" in caught.value.message
    assert fake_transport.total_calls == 0


async def test_negative_price_names_the_row_and_column(client: AsyncClient) -> None:
    rows = [
        {"model": "a", "input": 1.0, "output": 2.0, "checked_on": "2026-12-10"},
        {"model": "b", "input": -1, "output": 2.0, "checked_on": "2026-12-10"},
    ]
    response = await client.patch("/api/v1/settings/", json={"prices": rows})
    assert response.status_code == 400
    assert "第 2 列" in response.json()["detail"] and "輸入單價" in response.json()["detail"]


async def test_invalid_date_is_rejected(client: AsyncClient) -> None:
    row = {"model": "a", "input": 1.0, "output": 2.0, "checked_on": "2026-13-01"}
    response = await client.patch("/api/v1/settings/", json={"prices": [row]})
    assert response.status_code == 400
    assert "查價日期" in response.json()["detail"]


async def test_blank_or_duplicate_model_names_are_rejected(client: AsyncClient) -> None:
    assert (await client.patch("/api/v1/settings/", json={"text_model": "   "})).status_code == 400
    rows = [{"model": "a", "checked_on": "2026-12-10"}, {"model": " a ", "checked_on": "2026-12-10"}]
    assert (await client.patch("/api/v1/settings/", json={"prices": rows})).status_code == 400


async def test_a_rejected_patch_changes_nothing(client: AsyncClient) -> None:
    bad = [{"model": "a", "input": -1, "checked_on": "2026-12-10"}]
    response = await client.patch("/api/v1/settings/", json={"text_model": "other", "prices": bad})
    assert response.status_code == 400
    assert (await client.get("/api/v1/settings/")).json()["text_model"] == "gemini-3.5-flash"


async def test_old_price_rows_are_flagged_stale(client: AsyncClient) -> None:
    old = (date.today() - timedelta(days=200)).isoformat()
    fresh = date.today().isoformat()
    rows = [
        {"model": "old", "input": 1, "output": 1, "checked_on": old},
        {"model": "fresh", "input": 1, "output": 1, "checked_on": fresh},
    ]
    body = (await client.patch("/api/v1/settings/", json={"prices": rows})).json()
    assert [(p["model"], p["stale"]) for p in body["prices"]] == [("old", True), ("fresh", False)]


async def test_changing_the_price_keeps_history(client: AsyncClient, fake_transport: FakeTransport) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    fake_transport.text = ANSWER
    fake_transport.usage = TransportUsage(1000, 200, 300)
    await get_gateway().generate_json("answer", "s", "p", {"type": "object"})
    rows = [
        {"model": "gemini-3.5-flash", "input": 2.0, "output": 9.0, "checked_on": "2026-12-11"},
        {"model": "gemini-embedding-2", "input": 0.2, "checked_on": "2026-12-10"},
    ]
    assert (await client.patch("/api/v1/settings/", json={"prices": rows})).status_code == 200
    async with async_session_factory() as db:
        [old] = (await db.execute(select(LlmUsage))).scalars().all()
        assert old.price_input == 1.5
        assert old.cost_usd == pytest.approx(0.006)
    await get_gateway().generate_json("answer", "s", "p", {"type": "object"})
    async with async_session_factory() as db:
        newest = (await db.execute(select(LlmUsage).order_by(LlmUsage.id.desc()))).scalars().first()
        assert newest is not None
        assert newest.price_input == 2.0
        assert newest.cost_usd == pytest.approx(0.0065)


async def test_changing_the_text_model_is_used_by_the_next_call(
    client: AsyncClient, fake_transport: FakeTransport
) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    await client.patch("/api/v1/settings/", json={"text_model": " gemini-3.5-flash-lite "})
    fake_transport.text = ANSWER
    result = await get_gateway().generate_json("answer", "s", "p", {"type": "object"})
    assert fake_transport.generate_calls[0]["model"] == "gemini-3.5-flash-lite"
    assert result.usage.model == "gemini-3.5-flash-lite"
    assert result.usage.cost_usd is None  # 單價表沒有這個模型:未知,不是 0
    async with async_session_factory() as db:
        [row] = (await db.execute(select(LlmUsage))).scalars().all()
        assert (row.model, row.cost_usd, row.price_input) == ("gemini-3.5-flash-lite", None, None)
