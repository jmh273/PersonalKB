"""概念圖列表端點(concept-graph-section 2.1,design D3):走 HTTP、真實 SQLite、知識庫位置在 tmp_path。

預期值全是 design D3 的字面值;樣本在測試裡自己造,不讀 repo 的 KnowledgeBase。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.config import settings
from tests.unit.vt_fixture import new_category

GRAPH_FILE = ".pkb-graph.json"
JSON_TYPE = {"Content-Type": "application/json"}
LIST_URL = "/api/v1/graphs/"


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def graph_doc(**overrides: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "format": "pkb-concept-graph",
        "version": 1,
        "title": "測試圖",
        "sources": [{"id": "s1", "file": "缺.txt"}],
        "concepts": [
            {"id": "a", "label": "甲", "refs": [{"source": "s1", "line_from": 1, "line_to": 2}]},
            {"id": "b", "label": "乙", "refs": [{"source": "s1", "line_from": 3, "line_to": 4}]},
            {"id": "c", "label": "丙"},
        ],
        "relations": [
            {"from": "a", "to": "b", "type": "belongs_to"},
            {"from": "b", "to": "c", "type": "belongs_to"},
        ],
        "groups": [{"id": "g", "label": "群", "concepts": ["a", "b"]}],
    }
    doc.update(overrides)
    return doc


def body(doc: dict[str, Any] | None = None) -> bytes:
    return json.dumps(graph_doc() if doc is None else doc, ensure_ascii=False).encode("utf-8")


async def put(client: AsyncClient, category_id: int, data: bytes) -> Any:
    return await client.put(f"/api/v1/categories/{category_id}/graph", content=data, headers=JSON_TYPE)


def snapshot(root: Path) -> list[tuple[str, int, int]]:
    return sorted(
        (str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")
    )


async def test_lists_only_categories_with_a_graph_in_category_order_with_literal_fields(
    client: AsyncClient, kb_dir: Path
) -> None:
    # 建立順序 mid、zeta、alpha:名稱順序(alpha、mid、zeta)既不是 id 正序也不是倒序。
    mid = await new_category(client, "mid-中段")
    meeting = await new_category(client, "zeta-會議")
    zh = await new_category(client, "alpha-中醫")
    await new_category(client, "沒有圖")
    assert (await put(client, mid, body(graph_doc(title="中段圖")))).status_code == 200
    assert (await put(client, meeting, body(graph_doc(title=None)))).status_code == 200
    assert (await put(client, zh, body())).status_code == 200
    response = await client.get(LIST_URL)
    assert response.status_code == 200, response.text
    rows = response.json()
    # 順序與分類清單相同(name_key、id)
    assert [r["category_id"] for r in rows] == [zh, mid, meeting]
    assert [r["category_name"] for r in rows] == ["alpha-中醫", "mid-中段", "zeta-會議"]
    assert len(rows) == 3
    by_id = {r["category_id"]: r for r in rows}
    for row in rows:
        assert sorted(row) == [
            "category_id", "category_name", "concepts", "error", "groups",
            "relations", "status", "title", "updated_at",
        ]  # fmt: skip
    assert {k: v for k, v in by_id[zh].items() if k != "updated_at"} == {
        "category_id": zh,
        "category_name": "alpha-中醫",
        "status": "ok",
        "error": None,
        "title": "測試圖",
        "concepts": 3,
        "relations": 2,
        "groups": 1,
    }
    assert {k: v for k, v in by_id[meeting].items() if k != "updated_at"} == {
        "category_id": meeting,
        "category_name": "zeta-會議",
        "status": "ok",
        "error": None,
        "title": None,
        "concepts": 3,
        "relations": 2,
        "groups": 1,
    }


async def test_a_non_json_file_is_an_error_row_and_does_not_fail_the_list(client: AsyncClient, kb_dir: Path) -> None:
    good = await new_category(client, "好圖")
    bad = await new_category(client, "壞圖")
    assert (await put(client, good, body())).status_code == 200
    (kb_dir / "壞圖" / GRAPH_FILE).write_bytes(b"{ broken")
    response = await client.get(LIST_URL)
    assert response.status_code == 200, response.text
    by_id = {r["category_id"]: r for r in response.json()}
    assert len(by_id) == 2
    assert by_id[good]["status"] == "ok" and by_id[good]["error"] is None
    row = by_id[bad]
    assert row["status"] == "error"
    assert row["error"].startswith("概念圖檔無法讀取:")
    assert row["title"] is None and row["concepts"] is None
    assert row["relations"] is None and row["groups"] is None
    assert row["category_name"] == "壞圖"


async def test_a_version_2_file_is_an_error_row_with_the_same_reason_as_the_single_get(
    client: AsyncClient, kb_dir: Path
) -> None:
    category = await new_category(client, "舊版")
    await new_category(client, "好圖")
    (kb_dir / "舊版" / GRAPH_FILE).write_bytes(body(graph_doc(version=2)))
    single = await client.get(f"/api/v1/categories/{category}/graph")
    assert single.status_code == 400
    response = await client.get(LIST_URL)
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["status"] == "error"
    assert rows[0]["error"] == single.json()["detail"]
    assert rows[0]["error"] == "概念圖檔無法讀取:這個概念圖是版本 2,本程式只支援版本 1"
    assert rows[0]["concepts"] is None


async def test_no_graph_at_all_is_an_empty_array(client: AsyncClient, kb_dir: Path) -> None:
    await new_category(client, "沒有圖")
    response = await client.get(LIST_URL)
    assert response.status_code == 200
    assert response.json() == []


async def test_an_invalid_kb_location_is_503_with_the_reason(
    client: AsyncClient, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await new_category(client, "中醫")
    monkeypatch.setattr(settings, "KB_DIR", "relative\\kb")
    response = await client.get(LIST_URL)
    assert response.status_code == 503
    assert response.json()["detail"]


async def test_updated_at_is_the_file_mtime_in_iso_8601_with_a_timezone(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await put(client, category, body())).status_code == 200
    rows = (await client.get(LIST_URL)).json()
    parsed = datetime.fromisoformat(rows[0]["updated_at"])
    assert parsed.tzinfo is not None
    mtime = (kb_dir / "中醫" / GRAPH_FILE).stat().st_mtime
    assert abs(parsed.timestamp() - mtime) < 1


async def test_listing_does_not_touch_the_knowledge_base(client: AsyncClient, kb_dir: Path) -> None:
    good = await new_category(client, "好圖")
    await new_category(client, "壞圖")
    assert (await put(client, good, body())).status_code == 200
    (kb_dir / "壞圖" / GRAPH_FILE).write_bytes(b"{ broken")
    before = snapshot(kb_dir)
    assert before
    assert (await client.get(LIST_URL)).status_code == 200
    assert snapshot(kb_dir) == before


async def test_an_import_shows_up_at_once_and_a_delete_removes_it(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await client.get(LIST_URL)).json() == []
    assert (await put(client, category, body())).status_code == 200
    rows = (await client.get(LIST_URL)).json()
    assert [r["category_id"] for r in rows] == [category]
    assert (await client.delete(f"/api/v1/categories/{category}/graph")).status_code == 204
    assert (await client.get(LIST_URL)).json() == []
