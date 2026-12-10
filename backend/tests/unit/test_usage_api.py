"""用量彙總:費用未知不以 0 計入;全部未知為 null。預期值手算。"""

import pytest
from httpx import AsyncClient

from app.database import async_session_factory
from app.services.usage import UsageRecord, record_usage


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def _write(purpose: str, model: str, cost: float | None, *, ok: bool = True) -> None:
    async with async_session_factory() as db:
        await record_usage(
            db,
            UsageRecord(
                purpose=purpose, model=model, input_tokens=10, output_tokens=2, thinking_tokens=3,
                price_input=None, price_output=None, cost_usd=cost, ok=ok,
                error_code=None if ok else "network", estimated=False,
            ),
        )  # fmt: skip


async def _seed() -> None:
    await _write("answer", "m-answer", 0.006)
    await _write("answer", "m-answer", 0.004)
    await _write("index_embedding", "X", None)
    await _write("index_embedding", "X", 0.015)
    await _write("index_embedding", "X", 0.005, ok=False)
    await _write("query_embedding", "Y", None)


def _by_key(groups: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    return {str(g["key"]): g for g in groups}


async def test_summary_groups_by_purpose_model_and_total(client: AsyncClient) -> None:
    await _seed()
    body = (await client.get("/api/v1/usage/")).json()
    purposes = _by_key(body["by_purpose"])
    assert purposes["answer"]["cost_usd"] == pytest.approx(0.010)
    assert purposes["answer"]["unknown_cost_calls"] == 0
    assert purposes["answer"]["calls"] == 2
    assert purposes["index_embedding"]["cost_usd"] == pytest.approx(0.02)
    assert purposes["index_embedding"]["unknown_cost_calls"] == 1
    models = _by_key(body["by_model"])
    assert models["X"]["cost_usd"] == pytest.approx(0.02)
    assert models["X"]["unknown_cost_calls"] == 1


async def test_a_group_with_only_unknown_costs_is_null_not_zero(client: AsyncClient) -> None:
    await _seed()
    body = (await client.get("/api/v1/usage/")).json()
    group = _by_key(body["by_purpose"])["query_embedding"]
    assert group["cost_usd"] is None
    assert group["unknown_cost_calls"] == 1


async def test_failures_count_ok_false_rows(client: AsyncClient) -> None:
    await _seed()
    body = (await client.get("/api/v1/usage/")).json()
    assert _by_key(body["by_purpose"])["index_embedding"]["failures"] == 1
    assert _by_key(body["by_purpose"])["answer"]["failures"] == 0
    assert body["total"]["failures"] == 1


async def test_total_is_the_sum_of_the_groups(client: AsyncClient) -> None:
    await _seed()
    total = (await client.get("/api/v1/usage/")).json()["total"]
    assert total["key"] == "total"
    assert total["calls"] == 6
    assert (total["input_tokens"], total["output_tokens"], total["thinking_tokens"]) == (60, 12, 18)
    assert total["cost_usd"] == pytest.approx(0.030)  # 0.006 + 0.004 + 0.015 + 0.005
    assert total["unknown_cost_calls"] == 2


async def test_empty_usage(client: AsyncClient) -> None:
    body = (await client.get("/api/v1/usage/")).json()
    assert body["by_purpose"] == [] and body["by_model"] == []
    assert body["total"]["calls"] == 0 and body["total"]["cost_usd"] is None
