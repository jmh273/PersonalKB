"""kg convert 的測試(自造兩份原檔、names、迷你 graph.json,不讀 KnowledgeBase)。"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.kg.__main__ import main

# 上限 12、每行 5 字元(含換行):A 檔切成 [1-2][3-4][5-6] 三段;B 檔一段
A_BYTES = b"\xef\xbb\xbf" + b"a111\na222\na333\nm n_\na555\na666\n"
B_BYTES = b"b111\nb222\n"
LIMIT = "12"


def _setup(tmp_path: Path, graph: dict[str, Any]) -> list[str]:
    src = tmp_path / "src"
    src.mkdir()
    (src / "AAA.txt").write_bytes(A_BYTES)
    (src / "BBB.txt").write_bytes(B_BYTES)
    names = tmp_path / "names.json"
    names.write_text('{"B1": "BBB", "A1": "AAA"}', encoding="utf-8")
    g = tmp_path / "graph.json"
    g.write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
    return [
        "convert", "--graph", str(g), "--sources", str(src), "--names", str(names),
        "--out", str(tmp_path / "out" / "g.pkb-graph.json"), "--limit", LIMIT,
        "--title", "測試圖",
    ]  # fmt: skip


def _graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "c1", "label": "333", "community_name": "T1", "rationale": "R1",
             "source_file": "A1-02.txt"},
            {"id": "c2", "label": "b222", "source_file": "B1-01.txt"},
            {"id": "c3", "label": "zzz", "community_name": "", "rationale": "",
             "source_file": "A1-03.txt"},
            {"id": "c4", "label": "m", "source_file": "weird.md"},
            {"id": "c5", "label": "n", "source_file": "A1-02.txt"},
        ],
        "links": [
            {"source": "c1", "target": "c2", "relation": "treated_by",
             "confidence": "AMBIGUOUS", "source_file": "A1-02.txt"},
            {"source": "c4", "target": "c5", "relation": "causes",
             "confidence": "INFERRED", "source_file": "A1-02.txt"},
            {"source": "c1", "target": "c1", "relation": "references",
             "confidence": "EXTRACTED", "source_file": "A1-02.txt"},
            {"source": "c1", "target": "ghost", "relation": "references",
             "confidence": "EXTRACTED", "source_file": "A1-02.txt"},
            {"source": "c2", "target": "c3", "relation": "references",
             "confidence": "weird", "source_file": "B1-01.txt"},
        ],
        "hyperedges": [
            {"id": "g1", "label": "G1", "nodes": ["c1", "c2", "ghost"]},
            {"id": "g2", "label": "G2", "nodes": ["c1", "ghost"]},
        ],
        "graph": {"hyperedges": [{"id": "g1", "label": "G1", "nodes": ["c1", "c2", "ghost"]}]},
    }  # fmt: skip


def _run(tmp_path: Path, graph: dict[str, Any]) -> tuple[dict[str, Any], str, bytes]:
    argv = _setup(tmp_path, graph)
    assert main(argv) == 0
    raw = (tmp_path / "out" / "g.pkb-graph.json").read_bytes()
    return json.loads(raw.decode("utf-8")), "", raw


def _concept(doc: dict[str, Any], cid: str) -> dict[str, Any]:
    return next(c for c in doc["concepts"] if c["id"] == cid)


def test_concept_ref_lines_of_third_part(tmp_path: Path) -> None:
    g = _graph()
    g["nodes"][2]["source_file"] = "A1-03.txt"
    doc, _, _ = _run(tmp_path, g)
    assert _concept(doc, "c3")["refs"] == [{"source": "s1", "line_from": 5, "line_to": 6}]
    assert _concept(doc, "c1")["refs"][0]["line_from"] == 3
    assert _concept(doc, "c1")["refs"][0]["line_to"] == 4


def test_sources_sorted_by_file_name_with_sha256(tmp_path: Path) -> None:
    doc, _, _ = _run(tmp_path, _graph())
    assert doc["sources"] == [
        {"id": "s1", "file": "AAA.txt", "sha256": hashlib.sha256(A_BYTES).hexdigest()},
        {"id": "s2", "file": "BBB.txt", "sha256": hashlib.sha256(B_BYTES).hexdigest()},
    ]
    assert _concept(doc, "c2")["refs"][0]["source"] == "s2"


def test_field_mapping_and_confidence(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path, _graph())
    assert main(argv) == 0
    doc = json.loads((tmp_path / "out" / "g.pkb-graph.json").read_bytes().decode("utf-8"))
    c1 = _concept(doc, "c1")
    assert c1["topic"] == "T1"
    assert c1["note"] == "R1"
    assert "topic" not in _concept(doc, "c3")  # 空字串省略
    assert "note" not in _concept(doc, "c3")
    rels = {(r["from"], r["to"]): r for r in doc["relations"]}
    assert rels[("c1", "c2")]["confidence"] == "ambiguous"
    assert rels[("c4", "c5")]["confidence"] == "inferred"
    assert rels[("c2", "c3")]["confidence"] == "extracted"  # 未知信心
    assert rels[("c1", "c2")]["type"] == "treated_by"
    out = capsys.readouterr().out
    assert "警告 2" in out  # 未知信心 1 + 不符樣式的 source_file 1


def test_self_loop_and_dangling_relations_dropped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _setup(tmp_path, _graph())
    assert main(argv) == 0
    doc = json.loads((tmp_path / "out" / "g.pkb-graph.json").read_bytes().decode("utf-8"))
    assert [(r["from"], r["to"]) for r in doc["relations"]] == [
        ("c1", "c2"),
        ("c4", "c5"),
        ("c2", "c3"),
    ]
    out = capsys.readouterr().out
    assert "關係 3" in out
    assert "丟棄關係 2" in out


def test_groups_dedup_and_member_filter(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _setup(tmp_path, _graph())
    assert main(argv) == 0
    doc = json.loads((tmp_path / "out" / "g.pkb-graph.json").read_bytes().decode("utf-8"))
    assert doc["groups"] == [{"id": "g1", "label": "G1", "concepts": ["c1", "c2"]}]
    out = capsys.readouterr().out
    assert "群組 1" in out
    assert "丟棄群組 1" in out


def test_unparsable_source_file_keeps_concept_without_refs(tmp_path: Path) -> None:
    doc, _, _ = _run(tmp_path, _graph())
    c4 = _concept(doc, "c4")
    assert c4["label"] == "m"
    assert "refs" not in c4


@pytest.mark.parametrize("bad", ["A1-09.txt", "ZZ-01.txt"])
def test_bad_segment_or_unknown_short_fails_without_output(tmp_path: Path, bad: str) -> None:
    g = _graph()
    g["nodes"][0]["source_file"] = bad
    argv = _setup(tmp_path, g)
    assert main(argv) != 0
    assert not (tmp_path / "out").exists()


def test_names_mismatch_fails_without_output(tmp_path: Path) -> None:
    argv = _setup(tmp_path, _graph())
    (tmp_path / "names.json").write_text('{"A1": "AAA", "B1": "nomatch"}', encoding="utf-8")
    assert main(argv) != 0
    assert not (tmp_path / "out").exists()


def test_anchor_line_rules(tmp_path: Path) -> None:
    doc, _, _ = _run(tmp_path, _graph())
    # 概念:段內第一個含標籤的行
    assert _concept(doc, "c1")["refs"][0]["anchor_line"] == 3
    assert _concept(doc, "c5")["refs"][0]["anchor_line"] == 4
    assert _concept(doc, "c2")["refs"][0]["anchor_line"] == 2
    # 找不到 → 沒有該鍵,範圍不變
    c3 = _concept(doc, "c3")
    assert c3["refs"] == [{"source": "s1", "line_from": 5, "line_to": 6}]
    rels = {(r["from"], r["to"]): r for r in doc["relations"]}
    # 關係:第一個同時含兩端標籤的行
    assert rels[("c4", "c5")]["refs"] == [
        {"source": "s1", "line_from": 3, "line_to": 4, "anchor_line": 4}
    ]
    # 沒有同時含兩端標籤的行 → 沒有 anchor_line,line_from/line_to 不變
    assert rels[("c1", "c2")]["refs"] == [{"source": "s1", "line_from": 3, "line_to": 4}]


def test_output_encoding_and_envelope(tmp_path: Path) -> None:
    doc, _, raw = _run(tmp_path, _graph())
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8")  # 合法 UTF-8
    assert "測試圖".encode() in raw  # ensure_ascii=False
    assert doc["format"] == "pkb-concept-graph"
    assert doc["version"] == 1
    assert list(doc.keys()) == [
        "format", "version", "title", "sources", "concepts", "relations", "groups"
    ]  # fmt: skip
    assert all(c["aliases"] == [] for c in doc["concepts"])
