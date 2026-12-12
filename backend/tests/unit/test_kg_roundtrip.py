"""轉換工具輸出 ↔ 產品驗證交叉(knowledge-graph 5.1)。

本檔是唯一同時 import `tools.kg` 與 `app` 的測試。資料全部在 tmp_path 自造,不讀 KnowledgeBase。
"""

import json
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.services.graph.format import parse_concept_graph
from app.services.library.errors import InvalidInputError
from tests.unit.vt_fixture import import_prefix, make_group, new_category
from tools.kg.__main__ import main

JSON_TYPE = {"Content-Type": "application/json"}
# 原檔(= 匯入後的 .polished.txt):第 1、3、5 行有字,第 2、4 行是空行
LINES = ("a1", "", "b2", "", "c3")
CUES = [(0, 800, "a1"), (5000, 5800, "b2"), (12000, 12800, "c3")]


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def _make_graph_json(tmp_path: Path) -> Path:
    graph: dict[str, Any] = {
        "nodes": [
            {"id": "n1", "label": "a1", "community_name": "T", "source_file": "R-01.txt"},
            {"id": "n2", "label": "c3", "source_file": "R-01.txt"},
        ],
        "links": [
            {"source": "n1", "target": "n2", "relation": "references", "confidence": "EXTRACTED",
             "source_file": "R-01.txt"},
        ],
        "hyperedges": [{"id": "g1", "label": "G", "nodes": ["n1", "n2"]}],
    }  # fmt: skip
    path = tmp_path / "graph.json"
    path.write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
    return path


def _convert(tmp_path: Path) -> bytes:
    src = tmp_path / "src"
    make_group(src, "錄", lines=LINES, cues=CUES)  # 錄.polished.txt 與 .polished.srt
    names = tmp_path / "names.json"
    names.write_text('{"R": "錄"}', encoding="utf-8")
    out = tmp_path / "out" / "g.pkb-graph.json"
    argv = [
        "convert", "--graph", str(_make_graph_json(tmp_path)), "--sources", str(src),
        "--names", str(names), "--out", str(out), "--title", "交叉測試",
    ]  # fmt: skip
    assert main(argv) == 0
    return out.read_bytes()


def test_converter_output_passes_the_product_validator(tmp_path: Path) -> None:
    data = _convert(tmp_path)
    graph = parse_concept_graph(data)
    assert graph.title == "交叉測試"
    assert len(graph.concepts) == 2 and len(graph.relations) == 1 and len(graph.groups) == 1


def test_a_version_2_copy_of_the_output_is_refused(tmp_path: Path) -> None:
    doc = json.loads(_convert(tmp_path).decode("utf-8"))
    doc["version"] = 2
    bad = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    with pytest.raises(InvalidInputError) as info:
        parse_concept_graph(bad)
    assert str(info.value) == "這個概念圖是版本 2,本程式只支援版本 1"


async def test_converter_output_imports_and_resolves_to_literal_start_times(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    data = _convert(tmp_path)
    category = await new_category(client, "中醫")
    await import_prefix(client, tmp_path / "src", "錄", category)
    url = f"/api/v1/categories/{category}/graph"
    put = await client.put(url, content=data, headers=JSON_TYPE)
    assert put.status_code == 200, put.text
    assert put.json()["unmatched"] == {"concepts": 0, "relations": 0, "files": []}

    got = await client.get(url)
    assert got.status_code == 200, got.text
    payload = got.json()
    assert payload["unmatched"] == {"concepts": 0, "relations": 0, "files": []}
    assert payload["sources"][0]["file"] == "錄.polished.txt"
    assert payload["sources"][0]["timed"] is True and payload["sources"][0]["stale"] is False
    # 第 1 行是第 1 個非空行 → 0 ms;第 5 行是第 3 個非空行 → 12000 ms
    starts = {c["label"]: c["refs"][0]["start_ms"] for c in payload["concepts"]}
    assert starts == {"a1": 0, "c3": 12000}
