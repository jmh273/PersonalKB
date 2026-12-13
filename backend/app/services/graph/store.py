"""概念圖的存放、匯入、讀取與刪除(design D1、D2、D6)。

概念圖檔在分類資料夾內(`.pkb-graph.json`),不進資料庫。🔴 寫入與刪除只呼叫 `kb_files` 的兩個原語
(`write_file_atomic`、`remove_file`),在 `kb_lock()` 內進行;讀檔用唯讀 `read_bytes`。
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category
from app.schemas.graph import (
    ConceptGraphRead,
    GraphConceptRead,
    GraphGroupRead,
    GraphImportResult,
    GraphRef,
    GraphRelationRead,
    GraphSource,
    GraphSummary,
    GraphUnmatched,
)
from app.services.graph import format as graph_format
from app.services.graph.format import ConceptGraph, parse_concept_graph
from app.services.graph.resolve import Resolution, resolve_graph
from app.services.library import kb_files, layout
from app.services.library.errors import (
    ConflictError,
    InvalidInputError,
    LibraryError,
    NotFoundError,
)
from app.services.library.kb_location import KbLocationError
from app.services.library.locks import kb_lock

NO_GRAPH = "這個分類還沒有概念圖"


class GraphTooLargeError(LibraryError):
    """概念圖檔超過大小上限(413)。"""


def graph_exists(category_name: str) -> bool:
    """分類資料夾內有沒有概念圖檔;知識庫位置設定無效時丟 KbLocationError。"""
    return layout.graph_file_path(category_name).is_file()


def has_graph_or_false(category_name: str) -> bool:
    """分類清單用:知識庫位置無效時視為沒有概念圖,不讓清單失敗。"""
    try:
        return graph_exists(category_name)
    except KbLocationError:
        return False


async def categories_have_graph(names: list[str]) -> list[bool]:
    return await asyncio.to_thread(lambda: [has_graph_or_false(name) for name in names])


async def _category(db: AsyncSession, category_id: int) -> Category:
    category = await db.get(Category, category_id)
    if category is None:
        raise NotFoundError("找不到這個分類")
    return category


def _to_unmatched(resolution: Resolution) -> GraphUnmatched:
    stats = resolution.unmatched
    return GraphUnmatched(concepts=stats.concepts, relations=stats.relations, files=list(stats.files))


async def import_graph(db: AsyncSession, category_id: int, data: bytes, *, replace: bool) -> GraphImportResult:
    category = await _category(db, category_id)
    if len(data) > graph_format.MAX_GRAPH_BYTES:
        raise GraphTooLargeError(graph_format.TOO_LARGE_MESSAGE)
    graph = parse_concept_graph(data)  # 驗證不過 → InvalidInputError,知識庫內不產生任何檔
    name = category.name
    async with kb_lock():
        path = layout.graph_file_path(name)
        if not replace and await asyncio.to_thread(path.is_file):
            raise ConflictError(f"分類「{name}」已有概念圖")
        await asyncio.to_thread(kb_files.create_category_dir, name)
        await asyncio.to_thread(kb_files.write_file_atomic, path, data)
    resolution = await resolve_graph(db, category_id, graph, with_times=False)
    return GraphImportResult(
        concepts=len(graph.concepts),
        relations=len(graph.relations),
        groups=len(graph.groups),
        unmatched=_to_unmatched(resolution),
    )


async def _load(path: Path) -> ConceptGraph:
    try:
        data = await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError as exc:
        raise NotFoundError(NO_GRAPH) from exc
    except OSError as exc:
        raise ConflictError(f"概念圖檔無法讀取:{exc.strerror or exc}") from exc
    try:
        return parse_concept_graph(data)
    except InvalidInputError as exc:
        raise InvalidInputError(f"概念圖檔無法讀取:{exc.message}") from exc


def _refs(refs: list[graph_format.GraphRef], resolution: Resolution) -> list[GraphRef]:
    return [
        GraphRef(
            source=ref.source,
            line_from=ref.line_from,
            line_to=ref.line_to,
            anchor_line=ref.anchor_line,
            start_ms=resolution.start_ms(ref),
        )
        for ref in refs
    ]


async def read_graph(db: AsyncSession, category_id: int) -> ConceptGraphRead:
    category = await _category(db, category_id)
    graph = await _load(layout.graph_file_path(category.name))
    resolution = await resolve_graph(db, category_id, graph)
    sources: list[GraphSource] = []
    for source in graph.sources:
        match = resolution.matches[source.id]
        sources.append(
            GraphSource.model_validate(
                {
                    "id": source.id,
                    "file": source.file,
                    "item_id": match.item_id,
                    "item_title": match.item_title,
                    "kind": match.kind,
                    "doc_type": match.doc_type,
                    "timed": match.timed,
                    "stale": match.stale,
                }
            )
        )
    return ConceptGraphRead(
        category_id=category_id,
        title=graph.title,
        concepts=[
            GraphConceptRead(
                id=c.id, label=c.label, topic=c.topic, note=c.note, refs=_refs(c.refs, resolution)
            )
            for c in graph.concepts
        ],
        relations=[
            GraphRelationRead.model_validate(
                {
                    "from": r.from_id,
                    "to": r.to_id,
                    "type": r.type,
                    "confidence": r.confidence,
                    "refs": _refs(r.refs, resolution),
                }
            )
            for r in graph.relations
        ],
        groups=[GraphGroupRead(id=g.id, label=g.label, concepts=list(g.concepts)) for g in graph.groups],
        sources=sources,
        unmatched=_to_unmatched(resolution),
    )


async def delete_graph(db: AsyncSession, category_id: int) -> None:
    category = await _category(db, category_id)
    async with kb_lock():
        path = layout.graph_file_path(category.name)
        if not await asyncio.to_thread(path.is_file):
            raise NotFoundError(NO_GRAPH)
        await asyncio.to_thread(kb_files.remove_file, path)


def _summarize(category: Category) -> GraphSummary | None:
    """同步(在執行緒裡跑):一個分類的列表摘要;沒有圖檔、或檢查後到讀取前消失 → None。只讀。"""
    path = layout.graph_file_path(category.name)  # 位置設定無效 → KbLocationError,整個列表失敗
    if not path.is_file():
        return None
    updated_at: str | None
    try:
        updated_at = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
    except FileNotFoundError:
        return None
    except OSError:
        updated_at = None

    def failed(reason: str) -> GraphSummary:
        return GraphSummary(
            category_id=category.id,
            category_name=category.name,
            status="error",
            error=f"概念圖檔無法讀取:{reason}",
            title=None,
            concepts=None,
            relations=None,
            groups=None,
            updated_at=updated_at,
        )

    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return failed(exc.strerror or str(exc))
    try:
        graph = parse_concept_graph(data)
    except InvalidInputError as exc:
        return failed(exc.message)
    return GraphSummary(
        category_id=category.id,
        category_name=category.name,
        status="ok",
        error=None,
        title=graph.title,
        concepts=len(graph.concepts),
        relations=len(graph.relations),
        groups=len(graph.groups),
        updated_at=updated_at,
    )


async def list_graphs(db: AsyncSession) -> list[GraphSummary]:
    """所有有概念圖的分類的摘要(分類清單順序)。只讀、不取 kb_lock;單張壞檔只讓該筆 status="error"。"""
    categories = list((await db.execute(select(Category).order_by(Category.name_key, Category.id))).scalars())

    def collect() -> list[GraphSummary]:
        rows = (_summarize(category) for category in categories)
        return [row for row in rows if row is not None]

    return await asyncio.to_thread(collect)
