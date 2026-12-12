"""概念圖檔格式(版本 1)的驗證(純函式:輸入位元組,輸出解析後的資料或丟 InvalidInputError;不碰 HTTP、不碰檔案)。

規則見 design D3 與 `concept-graph-format` 規格:任何一條不符就整份拒絕,原因指出第幾筆、哪個欄位。
未列出的欄位一律忽略。`aliases` 讀進來、保留在資料裡,本版不顯示也不使用。
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.services.library.errors import InvalidInputError

FORMAT_NAME = "pkb-concept-graph"
SUPPORTED_VERSION = 1
MAX_GRAPH_BYTES = 20 * 1024 * 1024
TOO_LARGE_MESSAGE = "概念圖檔太大(上限 20 MiB)"
CONFIDENCES = ("extracted", "inferred", "ambiguous")

_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class GraphRef:
    source: str
    line_from: int
    line_to: int
    anchor_line: int | None


@dataclass(frozen=True)
class GraphSource:
    id: str
    file: str
    sha256: str | None


@dataclass(frozen=True)
class GraphConcept:
    id: str
    label: str
    topic: str | None
    note: str | None
    aliases: list[str]
    refs: list[GraphRef]


@dataclass(frozen=True)
class GraphRelation:
    from_id: str
    to_id: str
    type: str
    confidence: str
    refs: list[GraphRef]


@dataclass(frozen=True)
class GraphGroup:
    id: str
    label: str
    concepts: list[str]


@dataclass(frozen=True)
class ConceptGraph:
    title: str | None
    sources: list[GraphSource] = field(default_factory=list)
    concepts: list[GraphConcept] = field(default_factory=list)
    relations: list[GraphRelation] = field(default_factory=list)
    groups: list[GraphGroup] = field(default_factory=list)


def _fail(message: str) -> InvalidInputError:
    return InvalidInputError(message)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(owner: str, item: dict[str, Any], key: str, *, required: bool) -> str | None:
    value = item.get(key)
    if value is None:
        if required:
            raise _fail(f"{owner}的 {key} 必須是非空字串")
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise _fail(f"{owner}的 {key} 必須是{'非空' if required else ''}字串")
    return value


def _section(doc: dict[str, Any], key: str, *, required: bool) -> list[Any]:
    value = doc.get(key)
    if value is None:
        if required:
            raise _fail(f"缺少 {key}(必須是陣列)")
        return []
    if not isinstance(value, list):
        raise _fail(f"{key} 必須是陣列")
    return value


def _rows(name: str, rows: list[Any]) -> list[tuple[int, str, dict[str, Any]]]:
    out: list[tuple[int, str, dict[str, Any]]] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise _fail(f"{name}第 {index} 筆必須是物件")
        out.append((index, f"{name}第 {index} 筆", row))
    return out


def _positive_int(where: str, ref: dict[str, Any], key: str) -> int:
    value = ref.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise _fail(f"{where}的 {key} 必須是正整數")
    return value


def _parse_ref(where: str, ref: dict[str, Any], source_ids: set[str]) -> GraphRef:
    source = ref.get("source")
    if not isinstance(source, str) or source not in source_ids:
        raise _fail(f"{where}指向不存在的來源 {source}")
    line_from = _positive_int(where, ref, "line_from")
    line_to = _positive_int(where, ref, "line_to")
    if line_from > line_to:
        raise _fail(f"{where}的行號範圍不合法(line_from {line_from} 大於 line_to {line_to})")
    anchor = ref.get("anchor_line")
    if anchor is not None and (not _is_int(anchor) or not line_from <= anchor <= line_to):
        raise _fail(f"{where}的 anchor_line 必須是落在 {line_from} 到 {line_to} 之間的整數")
    return GraphRef(source, line_from, line_to, anchor)


def _parse_refs(owner: str, item: dict[str, Any], source_ids: set[str]) -> list[GraphRef]:
    raw_refs = item.get("refs")
    if raw_refs is None:
        return []
    if not isinstance(raw_refs, list):
        raise _fail(f"{owner}的 refs 必須是陣列")
    refs: list[GraphRef] = []
    for index, ref in enumerate(raw_refs, start=1):
        where = f"{owner}的第 {index} 筆出處"
        if not isinstance(ref, dict):
            raise _fail(f"{where}必須是物件")
        refs.append(_parse_ref(where, ref, source_ids))
    return refs


def _parse_sources(doc: dict[str, Any]) -> list[GraphSource]:
    sources: list[GraphSource] = []
    seen: set[str] = set()
    for _index, owner, row in _rows("來源", _section(doc, "sources", required=False)):
        source_id = _text(owner, row, "id", required=True)
        assert source_id is not None
        if source_id in seen:
            raise _fail(f"來源 id 重複:{source_id}")
        seen.add(source_id)
        file = _text(owner, row, "file", required=True)
        assert file is not None
        if "\\" in file or "/" in file:
            raise _fail(f"{owner}的 file「{file}」不合法:來源只能是檔名,不能含路徑")
        sha256 = _text(owner, row, "sha256", required=False)
        if sha256 is not None and not _SHA256_PATTERN.match(sha256):
            raise _fail(f"{owner}的 sha256 必須是 64 位十六進位")
        sources.append(GraphSource(source_id, file, sha256))
    return sources


def _parse_concepts(doc: dict[str, Any], source_ids: set[str]) -> list[GraphConcept]:
    rows = _rows("概念", _section(doc, "concepts", required=True))
    if not rows:
        raise _fail("概念圖至少要有一個概念")
    concepts: list[GraphConcept] = []
    seen: set[str] = set()
    for _index, owner, row in rows:
        concept_id = _text(owner, row, "id", required=True)
        label = _text(owner, row, "label", required=True)
        assert concept_id is not None and label is not None
        if concept_id in seen:
            raise _fail(f"概念 id 重複:{concept_id}")
        seen.add(concept_id)
        topic = _text(owner, row, "topic", required=False)
        note = _text(owner, row, "note", required=False)
        aliases_raw = row.get("aliases")
        if aliases_raw is None:
            aliases: list[str] = []
        elif isinstance(aliases_raw, list) and all(isinstance(a, str) for a in aliases_raw):
            aliases = list(aliases_raw)
        else:
            raise _fail(f"{owner}的 aliases 必須是字串陣列")
        concepts.append(
            GraphConcept(concept_id, label, topic, note, aliases, _parse_refs(owner, row, source_ids))
        )
    return concepts


def _parse_relations(doc: dict[str, Any], concept_ids: set[str], source_ids: set[str]) -> list[GraphRelation]:
    relations: list[GraphRelation] = []
    for _index, owner, row in _rows("關係", _section(doc, "relations", required=False)):
        ends: dict[str, str] = {}
        for key in ("from", "to"):
            value = row.get(key)
            if not isinstance(value, str) or value not in concept_ids:
                raise _fail(f"{owner}的 {key} 指向不存在的概念 {value}")
            ends[key] = value
        if ends["from"] == ends["to"]:
            raise _fail(f"{owner}的 from 與 to 是同一個概念 {ends['from']}")
        kind = row.get("type")
        if not isinstance(kind, str) or not _TYPE_PATTERN.match(kind):
            raise _fail(f"{owner}的 type 必須是小寫英文字母開頭、只含小寫英數與底線的字串")
        confidence = row.get("confidence", "extracted")
        if confidence not in CONFIDENCES:
            raise _fail(f"{owner}的 confidence 必須是 extracted、inferred、ambiguous 之一")
        relations.append(GraphRelation(ends["from"], ends["to"], kind, str(confidence), _parse_refs(owner, row, source_ids)))
    return relations


def _parse_groups(doc: dict[str, Any], concept_ids: set[str]) -> list[GraphGroup]:
    groups: list[GraphGroup] = []
    for _index, owner, row in _rows("群組", _section(doc, "groups", required=False)):
        group_id = _text(owner, row, "id", required=True)
        label = _text(owner, row, "label", required=True)
        assert group_id is not None and label is not None
        members = row.get("concepts")
        if not isinstance(members, list) or not all(isinstance(m, str) for m in members):
            raise _fail(f"{owner}的 concepts 必須是字串陣列")
        for member in members:
            if member not in concept_ids:
                raise _fail(f"{owner}的 concepts 含不存在的概念 {member}")
        groups.append(GraphGroup(group_id, label, list(members)))
    return groups


def parse_concept_graph(data: bytes) -> ConceptGraph:
    """位元組 → ConceptGraph;任何一條規則不符就丟 InvalidInputError(原因是給使用者看的中文)。"""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _fail("概念圖檔不是有效的 UTF-8 文字") from exc
    try:
        doc = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise _fail("這不是概念圖檔:內容不是有效的 JSON") from exc
    if not isinstance(doc, dict):
        raise _fail("這不是概念圖檔:最外層必須是 JSON 物件")
    if doc.get("format") != FORMAT_NAME:
        raise _fail(f"這不是概念圖檔:format 必須是 {FORMAT_NAME}")
    version = doc.get("version")
    if not _is_int(version):
        raise _fail(f"version 必須是整數 {SUPPORTED_VERSION},本程式只支援版本 {SUPPORTED_VERSION}")
    if version != SUPPORTED_VERSION:
        raise _fail(f"這個概念圖是版本 {version},本程式只支援版本 {SUPPORTED_VERSION}")
    title = _text("概念圖", doc, "title", required=False)
    sources = _parse_sources(doc)
    source_ids = {source.id for source in sources}
    concepts = _parse_concepts(doc, source_ids)
    concept_ids = {concept.id for concept in concepts}
    relations = _parse_relations(doc, concept_ids, source_ids)
    groups = _parse_groups(doc, concept_ids)
    return ConceptGraph(title, sources, concepts, relations, groups)
