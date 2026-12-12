"""概念圖 API(knowledge-graph 3.4):走 HTTP、真實 SQLite、知識庫位置在 tmp_path。契約欄位照 design D6 字面值。"""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.services.graph import format as graph_format
from tests.unit.doc_helpers import import_doc, write_doc
from tests.unit.vt_fixture import import_prefix, make_group, new_category

GRAPH_FILE = ".pkb-graph.json"
JSON_TYPE = {"Content-Type": "application/json"}


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def graph_doc(**overrides: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "format": "pkb-concept-graph",
        "version": 1,
        "title": "測試圖",
        "sources": [{"id": "s1", "file": "週會.polished.txt"}, {"id": "s2", "file": "缺.txt"}],
        "concepts": [
            {"id": "a", "label": "甲", "topic": "主題", "note": "說明", "aliases": ["別名"],
             "refs": [{"source": "s1", "line_from": 1, "line_to": 2, "anchor_line": 2}]},
            {"id": "b", "label": "乙", "refs": [{"source": "s2", "line_from": 3, "line_to": 4}]},
        ],
        "relations": [{"from": "a", "to": "b", "type": "belongs_to", "confidence": "inferred",
                       "refs": [{"source": "s1", "line_from": 1, "line_to": 1}]}],
        "groups": [{"id": "g", "label": "群", "concepts": ["a", "b"]}],
    }  # fmt: skip
    doc.update(overrides)
    return doc


def body(doc: dict[str, Any] | None = None) -> bytes:
    return json.dumps(graph_doc() if doc is None else doc, ensure_ascii=False, indent=1).encode("utf-8")


def url(category_id: int) -> str:
    return f"/api/v1/categories/{category_id}/graph"


async def put(client: AsyncClient, category_id: int, data: bytes, query: str = "") -> Any:
    return await client.put(url(category_id) + query, content=data, headers=JSON_TYPE)


async def test_put_stores_the_exact_bytes_and_reports_the_counts(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    data = b"\xef\xbb\xbf" + body()  # 帶 BOM、縮排:逐位元組保存,不重新序列化
    response = await put(client, category, data)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "concepts": 2,
        "relations": 1,
        "groups": 1,
        "unmatched": {"concepts": 2, "relations": 1, "files": ["缺.txt", "週會.polished.txt"]},
    }
    assert (kb_dir / "中醫" / GRAPH_FILE).read_bytes() == data
    assert sorted(p.name for p in (kb_dir / "中醫").iterdir()) == [GRAPH_FILE]


async def test_an_invalid_graph_is_400_and_creates_no_file(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    doc = graph_doc(version=2)
    response = await put(client, category, body(doc))
    assert response.status_code == 400
    assert response.json()["detail"] == "這個概念圖是版本 2,本程式只支援版本 1"
    assert list((kb_dir / "中醫").iterdir()) == []
    bad = graph_doc()
    bad["relations"][0]["to"] = "tcm_x"
    response = await put(client, category, body(bad))
    assert response.status_code == 400
    assert "關係第 1 筆" in response.json()["detail"] and "tcm_x" in response.json()["detail"]
    assert list((kb_dir / "中醫").iterdir()) == []


async def test_a_second_put_without_replace_is_409_and_keeps_the_old_file(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    first = body()
    assert (await put(client, category, first)).status_code == 200
    second = body(graph_doc(title="新的"))
    for query in ("", "?replace=false"):
        response = await put(client, category, second, query)
        assert response.status_code == 409
        assert response.json()["detail"] == "分類「中醫」已有概念圖"
        assert (kb_dir / "中醫" / GRAPH_FILE).read_bytes() == first


async def test_put_with_replace_true_replaces_the_file(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await put(client, category, body())).status_code == 200
    second = body(graph_doc(title="新的"))
    response = await put(client, category, second, "?replace=true")
    assert response.status_code == 200
    assert (kb_dir / "中醫" / GRAPH_FILE).read_bytes() == second
    assert (await client.get(url(category))).json()["title"] == "新的"
    assert sorted(p.name for p in (kb_dir / "中醫").iterdir()) == [GRAPH_FILE]


async def test_a_failed_replace_keeps_the_old_file(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    first = body()
    assert (await put(client, category, first)).status_code == 200
    response = await put(client, category, body(graph_doc(version=2)), "?replace=true")
    assert response.status_code == 400
    assert (kb_dir / "中醫" / GRAPH_FILE).read_bytes() == first


async def test_a_non_json_content_type_is_415(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    response = await client.put(url(category), content=body(), headers={"Content-Type": "text/plain"})
    assert response.status_code == 415
    assert response.json()["detail"] == "概念圖檔必須是 JSON"
    assert list((kb_dir / "中醫").iterdir()) == []
    ok = await client.put(url(category), content=body(), headers={"Content-Type": "application/json; charset=utf-8"})
    assert ok.status_code == 200


async def test_a_declared_oversize_body_is_413_and_is_not_read(
    client: AsyncClient, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "中醫")
    monkeypatch.setattr(graph_format, "MAX_GRAPH_BYTES", 100)
    consumed: list[bool] = []

    async def stream() -> AsyncIterator[bytes]:
        consumed.append(True)
        yield b"x" * 10

    response = await client.put(
        url(category), content=stream(), headers={**JSON_TYPE, "Content-Length": "101"}
    )
    assert response.status_code == 413
    assert "太大" in response.json()["detail"]
    assert consumed == []
    assert list((kb_dir / "中醫").iterdir()) == []


async def test_an_oversize_body_without_a_declared_length_is_413(
    client: AsyncClient, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = await new_category(client, "中醫")
    monkeypatch.setattr(graph_format, "MAX_GRAPH_BYTES", 100)

    async def stream() -> AsyncIterator[bytes]:
        yield b"x" * 60
        yield b"x" * 60

    response = await client.put(url(category), content=stream(), headers=JSON_TYPE)
    assert response.status_code == 413
    assert list((kb_dir / "中醫").iterdir()) == []


async def test_put_to_an_unknown_category_is_404(client: AsyncClient, kb_dir: Path) -> None:
    response = await put(client, 999999, body())
    assert response.status_code == 404
    assert response.json()["detail"] == "找不到這個分類"


async def test_get_returns_every_contract_field_and_never_aliases(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await put(client, category, body())).status_code == 200
    response = await client.get(url(category))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"category_id", "title", "concepts", "relations", "groups", "sources", "unmatched"}
    assert payload["category_id"] == category
    assert payload["title"] == "測試圖"
    first = payload["concepts"][0]
    assert first == {
        "id": "a",
        "label": "甲",
        "topic": "主題",
        "note": "說明",
        "refs": [{"source": "s1", "line_from": 1, "line_to": 2, "anchor_line": 2, "start_ms": None}],
    }
    assert payload["concepts"][1]["topic"] is None and payload["concepts"][1]["note"] is None
    assert payload["relations"] == [
        {
            "from": "a",
            "to": "b",
            "type": "belongs_to",
            "confidence": "inferred",
            "refs": [{"source": "s1", "line_from": 1, "line_to": 1, "anchor_line": None, "start_ms": None}],
        }
    ]
    assert payload["groups"] == [{"id": "g", "label": "群", "concepts": ["a", "b"]}]
    assert payload["sources"][0] == {
        "id": "s1",
        "file": "週會.polished.txt",
        "item_id": None,
        "item_title": None,
        "kind": None,
        "doc_type": None,
        "timed": False,
        "stale": False,
    }
    assert payload["unmatched"] == {"concepts": 2, "relations": 1, "files": ["缺.txt", "週會.polished.txt"]}
    assert "aliases" not in response.text


async def test_get_without_a_graph_is_404_with_the_reason(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    response = await client.get(url(category))
    assert response.status_code == 404
    assert response.json()["detail"] == "這個分類還沒有概念圖"


async def test_get_of_an_unknown_category_is_404(client: AsyncClient, kb_dir: Path) -> None:
    response = await client.get(url(999999))
    assert response.status_code == 404
    assert response.json()["detail"] == "找不到這個分類"


async def test_a_damaged_graph_file_is_400_with_the_unreadable_prefix(client: AsyncClient, kb_dir: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await put(client, category, body())).status_code == 200
    (kb_dir / "中醫" / GRAPH_FILE).write_bytes(b"{ broken")
    response = await client.get(url(category))
    assert response.status_code == 400
    assert response.json()["detail"].startswith("概念圖檔無法讀取:")


async def test_delete_removes_the_file_then_404_and_keeps_the_items(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "src", "週會")
    item_id = await import_prefix(client, tmp_path / "src", "週會", category)
    assert (await put(client, category, body())).status_code == 200
    assert (await client.delete(url(category))).status_code == 204
    assert not (kb_dir / "中醫" / GRAPH_FILE).exists()
    assert (await client.get(url(category))).status_code == 404
    again = await client.delete(url(category))
    assert again.status_code == 404
    assert again.json()["detail"] == "這個分類還沒有概念圖"
    assert item_id in [row["id"] for row in (await client.get("/api/v1/items/")).json()]
    assert (kb_dir / "中醫" / "週會.polished.txt").exists()


async def test_a_graph_imported_before_the_item_becomes_clickable_after_it(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    assert (await put(client, category, body())).status_code == 200
    before = (await client.get(url(category))).json()
    assert before["sources"][0]["item_id"] is None
    make_group(tmp_path / "src", "週會")
    item_id = await import_prefix(client, tmp_path / "src", "週會", category)
    after = (await client.get(url(category))).json()
    assert after["sources"][0]["item_id"] == item_id
    assert after["sources"][0]["item_title"] == "週會"
    assert after["sources"][0]["kind"] == "recording"
    assert after["unmatched"] == {"concepts": 1, "relations": 0, "files": ["缺.txt"]}


async def test_the_packaged_smoke_payload_gives_the_documented_results(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    """scripts/smoke_windows.ps1 的概念圖段送的就是這份本體;期待值與 design D11 的字面值相同。"""
    category = await new_category(client, "smoke")
    write_doc(tmp_path / "docs", "smoke-doc.txt", b"alpha line\r\n\r\nbeta line\r\n")
    item_id = await import_doc(client, tmp_path / "docs", "smoke-doc.txt", category)
    smoke = (
        '{"format":"pkb-concept-graph","version":1,"sources":[{"id":"s1","file":"smoke-doc.txt"},'
        '{"id":"s2","file":"missing.txt"}],"concepts":[{"id":"alpha","label":"alpha","refs":'
        '[{"source":"s1","line_from":1,"line_to":1}]},{"id":"beta","label":"beta","refs":'
        '[{"source":"s2","line_from":1,"line_to":1}]}],"relations":[{"from":"alpha","to":"beta","type":"belongs_to"}]}'
    ).encode("ascii")
    response = await put(client, category, smoke)
    assert response.status_code == 200
    result = response.json()
    assert (result["concepts"], result["relations"], result["unmatched"]["concepts"]) == (2, 1, 1)
    assert result["unmatched"]["files"] == ["missing.txt"]
    sources = {s["id"]: s for s in (await client.get(url(category))).json()["sources"]}
    assert sources["s1"]["item_id"] == item_id and sources["s2"]["item_id"] is None
    assert (await client.get(f"/api/v1/categories/{category}")).json()["has_graph"] is True
    assert (await put(client, category, smoke)).status_code == 409
