"""出處對應與播放時間(knowledge-graph 3.3):以真實 SQLite 造分類與項目,TXT/SRT 自造。"""

import json
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.database import async_session_factory
from app.models import Item
from app.services.graph import resolve
from app.services.graph.format import ConceptGraph, parse_concept_graph
from tests.unit.doc_helpers import docx_bytes, import_doc, sha, write_doc
from tests.unit.vt_fixture import import_prefix, make_group, new_category

NO_HASH = "0" * 64


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def graph_of(
    sources: list[tuple[str, str, str | None]],
    concepts: list[dict[str, Any]] | None = None,
    relations: list[dict[str, Any]] | None = None,
) -> ConceptGraph:
    doc: dict[str, Any] = {
        "format": "pkb-concept-graph",
        "version": 1,
        "sources": [
            {"id": sid, "file": file, **({"sha256": digest} if digest else {})}
            for sid, file, digest in sources
        ],
        "concepts": concepts if concepts is not None else [{"id": "a", "label": "甲"}, {"id": "b", "label": "乙"}],
        "relations": relations or [],
    }
    return parse_concept_graph(json.dumps(doc, ensure_ascii=False).encode("utf-8"))


def ref(source: str, line_from: int, line_to: int, anchor: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"source": source, "line_from": line_from, "line_to": line_to}
    if anchor is not None:
        out["anchor_line"] = anchor
    return out


async def run(category_id: int, graph: ConceptGraph) -> resolve.Resolution:
    async with async_session_factory() as db:
        return await resolve.resolve_graph(db, category_id, graph)


async def test_a_recording_matches_by_source_prefix_plus_polished_txt(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "src", "週會")
    item_id = await import_prefix(client, tmp_path / "src", "週會", category)
    result = await run(category, graph_of([("s1", "週會.polished.txt", None)]))
    match = result.matches["s1"]
    assert (match.item_id, match.item_title, match.kind, match.doc_type) == (item_id, "週會", "recording", None)
    assert match.timed is False and match.stale is False


async def test_a_document_matches_by_its_source_prefix(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    write_doc(tmp_path / "docs", "講義.txt", "第一行\n第二行\n".encode())
    item_id = await import_doc(client, tmp_path / "docs", "講義.txt", category)
    result = await run(category, graph_of([("s1", "講義.TXT", None)]))  # 不分大小寫
    match = result.matches["s1"]
    assert (match.item_id, match.kind, match.doc_type) == (item_id, "document", "txt")


async def test_a_numbered_title_still_matches_through_the_prefix(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "one", "第一集", lines=("甲",))
    make_group(tmp_path / "two", "第一集", lines=("乙",))
    first = await import_prefix(client, tmp_path / "one", "第一集", category)
    second = await import_prefix(client, tmp_path / "two", "第一集", category)
    assert (await client.delete(f"/api/v1/items/{first}")).status_code == 204
    result = await run(category, graph_of([("s1", "第一集.polished.txt", None)]))
    assert result.matches["s1"].item_id == second
    assert result.matches["s1"].item_title == "第一集 (2)"


async def test_the_knowledge_base_file_name_is_the_last_resort(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "src", "週會")
    item_id = await import_prefix(client, tmp_path / "src", "週會", category)
    async with async_session_factory() as db:
        await db.execute(update(Item).where(Item.id == item_id).values(source_prefix="完全不同"))
        await db.commit()
    result = await run(category, graph_of([("s1", "週會.polished.txt", None), ("s2", "nope.txt", None)]))
    assert result.matches["s1"].item_id == item_id
    assert result.matches["s2"].item_id is None


async def test_the_knowledge_base_file_name_of_a_document_matches_title_plus_extension(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "中醫")
    write_doc(tmp_path / "docs", "講義.docx", docx_bytes(["alpha beta gamma"]))
    item_id = await import_doc(client, tmp_path / "docs", "講義.docx", category)
    async with async_session_factory() as db:
        await db.execute(update(Item).where(Item.id == item_id).values(source_prefix="x"))
        await db.commit()
    result = await run(category, graph_of([("s1", "講義.docx", None)]))
    assert result.matches["s1"].item_id == item_id


async def test_an_item_of_another_category_does_not_count(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    mine = await new_category(client, "中醫")
    other = await new_category(client, "其他")
    make_group(tmp_path / "src", "週會")
    await import_prefix(client, tmp_path / "src", "週會", other)
    result = await run(mine, graph_of([("s1", "週會.polished.txt", None)]))
    assert result.matches["s1"].item_id is None
    assert result.matches["s1"].kind is None and result.matches["s1"].timed is False
    assert result.matches["s1"].stale is False


async def test_with_two_candidates_the_smaller_id_wins(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "one", "第一集", lines=("甲",))
    make_group(tmp_path / "two", "第一集", lines=("乙",))
    first = await import_prefix(client, tmp_path / "one", "第一集", category)
    second = await import_prefix(client, tmp_path / "two", "第一集", category)
    assert first < second
    result = await run(category, graph_of([("s1", "第一集.polished.txt", None)]))
    assert result.matches["s1"].item_id == first


async def test_a_different_hash_marks_the_source_stale_and_a_missing_hash_never_does(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "中醫")
    paths = make_group(tmp_path / "src", "週會")
    await import_prefix(client, tmp_path / "src", "週會", category)
    real = sha(paths["polished_txt"].read_bytes())
    result = await run(
        category,
        graph_of(
            [
                ("s1", "週會.polished.txt", real.upper()),
                ("s2", "週會.polished.txt", NO_HASH),
                ("s3", "週會.polished.txt", None),
            ]
        ),
    )
    assert [result.matches[k].stale for k in ("s1", "s2", "s3")] == [False, True, False]
    assert result.matches["s2"].item_id is not None  # 仍可點


async def _timed_recording(client: AsyncClient, tmp_path: Path, category: int) -> int:
    lines = ("a", "", "b", "", "c")
    cues = [(0, 800, "a"), (5000, 5800, "b"), (12000, 12800, "c")]
    make_group(tmp_path / "src", "錄", lines=lines, cues=cues)
    return await import_prefix(client, tmp_path / "src", "錄", category)


async def test_start_ms_uses_the_anchor_line_counted_in_non_empty_lines(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    await _timed_recording(client, tmp_path, category)
    graph = graph_of([("s1", "錄.polished.txt", None)])
    result = await run(category, graph)
    assert result.matches["s1"].timed is True
    # 第 5 行是第 3 個非空行 → 第 3 句 12000 ms
    assert result.start_ms(parse_ref("s1", 1, 5, 5)) == 12000
    assert result.start_ms(parse_ref("s1", 1, 5, 3)) == 5000


async def test_start_ms_walks_down_from_an_empty_start_line(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    await _timed_recording(client, tmp_path, category)
    result = await run(category, graph_of([("s1", "錄.polished.txt", None)]))
    assert result.start_ms(parse_ref("s1", 4, 5)) == 12000  # 第 4 行是空行,往下找到第 5 行
    assert result.start_ms(parse_ref("s1", 1, 2)) == 0  # 第 1 行就是第 1 句


async def test_start_ms_is_none_when_the_range_has_only_empty_lines_or_is_out_of_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category = await new_category(client, "中醫")
    await _timed_recording(client, tmp_path, category)
    result = await run(category, graph_of([("s1", "錄.polished.txt", None)]))
    assert result.start_ms(parse_ref("s1", 4, 4)) is None
    assert result.start_ms(parse_ref("s1", 40, 50)) is None


async def test_start_ms_is_none_when_the_recording_is_not_timed(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    # 有 SRT 但文字與 TXT 不同 → 對不齊、timed 為假;若誤把位置硬配成時間,這裡會拿到 1000 之類的值
    make_group(tmp_path / "src", "無時間", lines=("a", "b", "c"), cues=[(0, 800, "x"), (1000, 1800, "y"), (2000, 2800, "z")])
    await import_prefix(client, tmp_path / "src", "無時間", category)
    result = await run(category, graph_of([("s1", "無時間.polished.txt", None)]))
    assert result.matches["s1"].timed is False
    assert result.start_ms(parse_ref("s1", 1, 3, 2)) is None


async def test_start_ms_is_none_for_an_unmatched_source_or_a_document(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    write_doc(tmp_path / "docs", "講義.txt", b"one\ntwo\n")
    await import_doc(client, tmp_path / "docs", "講義.txt", category)
    result = await run(category, graph_of([("s1", "講義.txt", None), ("s2", "nope.txt", None)]))
    assert result.start_ms(parse_ref("s1", 1, 2)) is None
    assert result.start_ms(parse_ref("s2", 1, 2)) is None


async def test_unmatched_counts_and_sorted_file_names(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    category = await new_category(client, "中醫")
    make_group(tmp_path / "src", "好")
    await import_prefix(client, tmp_path / "src", "好", category)
    concepts: list[dict[str, Any]] = [
        {"id": "c1", "label": "一", "refs": [ref("s1", 1, 1)]},  # 對上
        {"id": "c2", "label": "二", "refs": [ref("s1", 1, 1), ref("s2", 1, 1)]},  # 有一筆對不上
        {"id": "c3", "label": "三", "refs": [ref("s3", 1, 1)]},  # 對不上
        {"id": "c4", "label": "四"},  # 沒有出處:不算對不上
    ]
    relations = [
        {"from": "c1", "to": "c2", "type": "causes", "refs": [ref("s1", 1, 1)]},
        {"from": "c1", "to": "c3", "type": "causes", "refs": [ref("s3", 2, 2)]},
        {"from": "c3", "to": "c4", "type": "causes", "refs": [ref("s2", 2, 2)]},
    ]
    graph = graph_of(
        [("s1", "好.polished.txt", None), ("s2", "b-缺.txt", None), ("s3", "a-缺.txt", None)], concepts, relations
    )
    result = await run(category, graph)
    assert result.unmatched.concepts == 2
    assert result.unmatched.relations == 2
    assert result.unmatched.files == ["a-缺.txt", "b-缺.txt"]


def parse_ref(source: str, line_from: int, line_to: int, anchor: int | None = None) -> Any:
    graph = graph_of([("s1", "x.txt", None), ("s2", "y.txt", None)], [{"id": "a", "label": "甲", "refs": [ref(source, line_from, line_to, anchor)]}, {"id": "b", "label": "乙"}])
    return graph.concepts[0].refs[0]
