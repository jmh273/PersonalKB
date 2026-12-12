"""graphify 的 graph.json → pkb-concept-graph 版本 1(設計 D3、D10)。"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .sources import ToolError, read_source, resolve_names
from .split_rule import DEFAULT_LIMIT, Segment, product_lines, split_text

_SOURCE_FILE = re.compile(r"^(?P<short>.+)-(?P<n>\d{2,})\.txt$")
_TYPE = re.compile(r"^[a-z][a-z0-9_]*$")
_CONFIDENCES = ("extracted", "inferred", "ambiguous")

Json = dict[str, Any]


@dataclass
class Summary:
    concepts: int = 0
    relations: int = 0
    groups: int = 0
    dropped_relations: int = 0
    dropped_groups: int = 0
    warnings: int = 0

    def line(self) -> str:
        return (
            f"概念 {self.concepts}、關係 {self.relations}、群組 {self.groups};"
            f"丟棄關係 {self.dropped_relations}、丟棄群組 {self.dropped_groups}、"
            f"警告 {self.warnings}"
        )


@dataclass
class _Source:
    file: str
    sha256: str
    segments: list[Segment]
    lines_of: dict[int, list[str]]  # 段號 → 段內各行(產品定義的行)


def _load_sources(
    sources_dir: Path, names: dict[str, str], limit: int
) -> dict[str, _Source]:
    loaded: dict[str, _Source] = {}
    for short, path in resolve_names(sources_dir, names).items():
        text, digest = read_source(path)
        segs = split_text(text, limit)
        loaded[short] = _Source(
            file=path.name,
            sha256=digest,
            segments=segs,
            lines_of={s.index: product_lines(s.text) for s in segs},
        )
    return loaded


def _locate(source_file: Any, srcs: dict[str, _Source], summary: Summary) -> tuple[str, Segment] | None:
    """source_file → (短名, 段);沒有或不符樣式 → None 並計警告;短名未知/段號超出 → 錯誤。"""
    m = _SOURCE_FILE.match(source_file) if isinstance(source_file, str) else None
    if m is None:
        summary.warnings += 1
        return None
    short, n = m.group("short"), int(m.group("n"))
    if short not in srcs:
        raise ToolError(f"source_file {source_file} 的短名 {short} 不在名稱對照裡")
    segs = srcs[short].segments
    if not 1 <= n <= len(segs):
        raise ToolError(f"source_file {source_file} 的段號 {n} 超出範圍(該檔共 {len(segs)} 段)")
    return short, segs[n - 1]


def _anchor(src: _Source, seg: Segment, labels: list[str]) -> int | None:
    """段內第一個同時含全部標籤的行(產品定義的行號);找不到 → None。"""
    for offset, line in enumerate(src.lines_of[seg.index]):
        if all(label and label in line for label in labels):
            return seg.line_from + offset
    return None


def _make_ref(
    located: tuple[str, Segment], srcs: dict[str, _Source], ids: dict[str, str], labels: list[str]
) -> Json:
    short, seg = located
    ref: Json = {"source": ids[short], "line_from": seg.line_from, "line_to": seg.line_to}
    anchor = _anchor(srcs[short], seg, labels)
    if anchor is not None:
        ref["anchor_line"] = anchor
    return ref


def _convert_concepts(
    nodes: list[Json], srcs: dict[str, _Source], ids: dict[str, str], summary: Summary
) -> list[Json]:
    out: list[Json] = []
    seen: set[str] = set()
    for node in nodes:
        cid = node.get("id")
        if not isinstance(cid, str) or not cid or cid in seen:
            summary.warnings += 1
            continue
        seen.add(cid)
        label = node.get("label") or cid
        concept: Json = {"id": cid, "label": label}
        if node.get("community_name"):
            concept["topic"] = node["community_name"]
        if node.get("rationale"):
            concept["note"] = node["rationale"]
        concept["aliases"] = []
        located = _locate(node.get("source_file"), srcs, summary)
        if located is not None:
            concept["refs"] = [_make_ref(located, srcs, ids, [label])]
        out.append(concept)
    return out


def _confidence(raw: Any, summary: Summary) -> str:
    value = raw.lower() if isinstance(raw, str) else ""
    if value in _CONFIDENCES:
        return value
    summary.warnings += 1
    return "extracted"


def _convert_relations(
    links: list[Json],
    labels: dict[str, str],
    srcs: dict[str, _Source],
    ids: dict[str, str],
    summary: Summary,
) -> list[Json]:
    out: list[Json] = []
    for link in links:
        a, b, rtype = link.get("source"), link.get("target"), link.get("relation")
        if a == b or a not in labels or b not in labels:
            summary.dropped_relations += 1
            continue
        if not isinstance(rtype, str) or not _TYPE.match(rtype):
            summary.dropped_relations += 1
            summary.warnings += 1
            continue
        rel: Json = {
            "from": a,
            "to": b,
            "type": rtype,
            "confidence": _confidence(link.get("confidence"), summary),
        }
        located = _locate(link.get("source_file"), srcs, summary)
        if located is not None:
            rel["refs"] = [_make_ref(located, srcs, ids, [labels[a], labels[b]])]
        out.append(rel)
    return out


def _convert_groups(graph: Json, labels: dict[str, str], summary: Summary) -> list[Json]:
    inner = graph.get("graph")
    raw: list[Any] = list(graph.get("hyperedges") or [])
    if isinstance(inner, dict):
        raw += list(inner.get("hyperedges") or [])
    out: list[Json] = []
    seen: set[str] = set()
    for edge in raw:
        gid = edge.get("id")
        if gid in seen:
            continue
        seen.add(gid)
        members = [m for m in edge.get("nodes") or [] if m in labels]
        if len(members) < 2:
            summary.dropped_groups += 1
            continue
        out.append({"id": gid, "label": edge.get("label") or gid, "concepts": members})
    return out


def convert_graph(
    graph: Json,
    sources_dir: Path,
    names: dict[str, str],
    *,
    limit: int = DEFAULT_LIMIT,
    title: str | None = None,
) -> tuple[Json, Summary]:
    summary = Summary()
    srcs = _load_sources(sources_dir, names, limit)
    ordered = sorted(srcs, key=lambda s: srcs[s].file)
    ids = {short: f"s{i}" for i, short in enumerate(ordered, 1)}

    concepts = _convert_concepts(list(graph.get("nodes") or []), srcs, ids, summary)
    labels = {c["id"]: c["label"] for c in concepts}
    relations = _convert_relations(list(graph.get("links") or []), labels, srcs, ids, summary)
    groups = _convert_groups(graph, labels, summary)

    doc: Json = {"format": "pkb-concept-graph", "version": 1}
    if title:
        doc["title"] = title
    doc["sources"] = [
        {"id": ids[s], "file": srcs[s].file, "sha256": srcs[s].sha256} for s in ordered
    ]
    doc["concepts"] = concepts
    doc["relations"] = relations
    doc["groups"] = groups
    summary.concepts, summary.relations, summary.groups = (
        len(concepts),
        len(relations),
        len(groups),
    )
    return doc, summary
