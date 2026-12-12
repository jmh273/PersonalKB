"""概念圖檔格式驗證(純函式;knowledge-graph 3.2)。預期的原因片段是 design D3 與規格的字面值。"""

import copy
import json
from typing import Any

import pytest

from app.services.graph.format import parse_concept_graph
from app.services.library.errors import InvalidInputError


def good() -> dict[str, Any]:
    return {
        "format": "pkb-concept-graph",
        "version": 1,
        "title": "測試圖",
        "sources": [{"id": "s1", "file": "a.polished.txt", "sha256": "ab" * 32}],
        "concepts": [
            {"id": "a", "label": "甲", "topic": "主題", "note": "說明", "aliases": ["別名"],
             "refs": [{"source": "s1", "line_from": 3, "line_to": 9, "anchor_line": 5}]},
            {"id": "b", "label": "乙"},
        ],
        "relations": [
            {"from": "a", "to": "b", "type": "treated_by", "confidence": "ambiguous",
             "refs": [{"source": "s1", "line_from": 1, "line_to": 1}]},
        ],
        "groups": [{"id": "g", "label": "群", "concepts": ["a", "b"]}],
    }  # fmt: skip


def raw(doc: Any) -> bytes:
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def reject(doc: Any) -> str:
    with pytest.raises(InvalidInputError) as info:
        parse_concept_graph(raw(doc) if not isinstance(doc, bytes) else doc)
    return info.value.message


def test_a_valid_graph_is_parsed() -> None:
    graph = parse_concept_graph(raw(good()))
    assert graph.title == "測試圖"
    assert [c.id for c in graph.concepts] == ["a", "b"]
    assert graph.concepts[0].refs[0].anchor_line == 5
    assert graph.relations[0].confidence == "ambiguous"
    assert graph.relations[0].from_id == "a"
    assert graph.groups[0].concepts == ["a", "b"]
    assert graph.sources[0].file == "a.polished.txt"


def test_a_utf8_bom_is_readable() -> None:
    graph = parse_concept_graph(b"\xef\xbb\xbf" + raw(good()))
    assert len(graph.concepts) == 2


def test_non_utf8_bytes_are_rejected() -> None:
    message = reject("甲".encode("big5") + b"\xff")
    assert "UTF-8" in message


def test_version_2_is_rejected_with_the_version_and_the_supported_one() -> None:
    doc = good()
    doc["version"] = 2
    assert reject(doc) == "這個概念圖是版本 2,本程式只支援版本 1"


def test_version_as_a_string_is_rejected() -> None:
    doc = good()
    doc["version"] = "1"
    assert "version" in reject(doc)


def test_a_graphify_graph_json_is_not_a_concept_graph() -> None:
    message = reject({"directed": True, "nodes": [], "links": []})
    assert "這不是概念圖檔" in message


def test_a_non_object_or_non_json_is_not_a_concept_graph() -> None:
    assert "這不是概念圖檔" in reject([1, 2])
    assert "這不是概念圖檔" in reject(b"not json")


def test_relation_pointing_to_a_missing_concept_names_the_row_and_the_id() -> None:
    doc = good()
    doc["relations"] = [good()["relations"][0]] * 11 + [
        {"from": "a", "to": "tcm_x", "type": "causes"}
    ]
    message = reject(doc)
    assert message == "關係第 12 筆的 to 指向不存在的概念 tcm_x"


def test_relation_with_a_missing_from_concept_and_self_loop_are_rejected() -> None:
    doc = good()
    doc["relations"] = [{"from": "zz", "to": "b", "type": "causes"}]
    assert "關係第 1 筆的 from 指向不存在的概念 zz" in reject(doc)
    doc["relations"] = [{"from": "a", "to": "a", "type": "causes"}]
    assert "關係第 1 筆" in reject(doc)


def test_duplicate_concept_id_names_the_id() -> None:
    doc = good()
    doc["concepts"] = [{"id": "a", "label": "甲"}, {"id": "a", "label": "乙"}]
    doc["relations"] = []
    doc["groups"] = []
    message = reject(doc)
    assert "重複" in message and "a" in message


def test_unknown_relation_type_is_accepted_but_a_malformed_one_is_not() -> None:
    doc = good()
    doc["relations"][0]["type"] = "prevents"
    assert parse_concept_graph(raw(doc)).relations[0].type == "prevents"
    doc["relations"][0]["type"] = "Prevents-1"
    assert "關係第 1 筆的 type" in reject(doc)


def test_confidence_defaults_to_extracted_and_unknown_is_rejected() -> None:
    doc = good()
    del doc["relations"][0]["confidence"]
    assert parse_concept_graph(raw(doc)).relations[0].confidence == "extracted"
    doc["relations"][0]["confidence"] = "EXTRACTED"
    assert "關係第 1 筆的 confidence" in reject(doc)


def test_at_least_one_concept_is_required() -> None:
    doc = good()
    doc["concepts"] = []
    doc["relations"] = []
    doc["groups"] = []
    assert "至少" in reject(doc)


def test_empty_label_and_empty_id_are_rejected() -> None:
    doc = good()
    doc["concepts"][1]["label"] = ""
    assert "概念第 2 筆的 label" in reject(doc)
    doc = good()
    doc["concepts"][0]["id"] = ""
    assert "概念第 1 筆的 id" in reject(doc)


def test_aliases_must_be_a_string_array() -> None:
    doc = good()
    doc["concepts"][0]["aliases"] = "別名"
    assert "概念第 1 筆的 aliases" in reject(doc)
    doc["concepts"][0]["aliases"] = [1]
    assert "概念第 1 筆的 aliases" in reject(doc)


def test_group_members_must_exist() -> None:
    doc = good()
    doc["groups"][0]["concepts"] = ["a", "nope"]
    message = reject(doc)
    assert "群組第 1 筆" in message and "nope" in message


def test_ref_to_a_missing_source_names_the_source() -> None:
    doc = good()
    doc["concepts"][0]["refs"][0]["source"] = "s9"
    assert "s9" in reject(doc)


def test_ref_with_from_greater_than_to_is_rejected() -> None:
    doc = good()
    doc["concepts"][0]["refs"][0].update({"line_from": 20, "line_to": 10, "anchor_line": None})
    del doc["concepts"][0]["refs"][0]["anchor_line"]
    assert "行號範圍不合法" in reject(doc)


def test_ref_lines_must_be_positive_integers() -> None:
    for bad in (0, -1, 1.5, "3", True):
        doc = good()
        doc["concepts"][0]["refs"][0].update({"line_from": bad, "line_to": 9, "anchor_line": 5})
        assert "line_from" in reject(doc) or "行號" in reject(doc)


def test_anchor_line_outside_the_range_is_rejected() -> None:
    for bad in (2, 10):
        doc = good()
        doc["concepts"][0]["refs"][0]["anchor_line"] = bad
        assert "anchor_line" in reject(doc)


def test_source_file_must_be_a_bare_file_name() -> None:
    for bad in ("D:\\錄音\\a.polished.txt", "dir/a.txt", ""):
        doc = good()
        doc["sources"][0]["file"] = bad
        assert "來源只能是檔名" in reject(doc) or "file" in reject(doc)
    doc = good()
    doc["sources"][0]["file"] = "D:\\錄音\\a.polished.txt"
    assert "來源只能是檔名" in reject(doc)


def test_duplicate_source_ids_are_rejected() -> None:
    doc = good()
    doc["sources"].append({"id": "s1", "file": "b.txt"})
    assert "s1" in reject(doc)


def test_sha256_must_be_64_hex_and_is_optional() -> None:
    doc = good()
    doc["sources"][0]["sha256"] = "abcd"
    assert "sha256" in reject(doc)
    doc["sources"][0]["sha256"] = "g" * 64
    assert "sha256" in reject(doc)
    doc["sources"][0]["sha256"] = "AB" * 32
    assert parse_concept_graph(raw(doc)).sources[0].sha256 == "AB" * 32
    del doc["sources"][0]["sha256"]
    assert parse_concept_graph(raw(doc)).sources[0].sha256 is None


def test_unknown_fields_are_ignored_and_aliases_are_kept_in_the_model() -> None:
    doc = good()
    doc["concepts"][0]["color"] = "red"
    doc["extra"] = {"x": 1}
    graph = parse_concept_graph(raw(doc))
    assert graph.concepts[0].aliases == ["別名"]


def test_optional_sections_may_be_omitted() -> None:
    doc = copy.deepcopy(good())
    for key in ("title", "sources", "relations", "groups"):
        del doc[key]
    for concept in doc["concepts"]:
        concept.pop("refs", None)
    graph = parse_concept_graph(raw(doc))
    assert graph.relations == [] and graph.groups == [] and graph.sources == []
    assert graph.title is None
