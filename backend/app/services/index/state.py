"""索引狀態(design D4):逐段「向量是否最新」、逐項目狀態、全域狀態與檢索候選段落。

「最新」不存資料庫,每次由向量說明檔與段落表算出(避免兩份真相):向量集載入成功、`model`/`dims`
等於目前設定、該段 id 在 `rows` 中且 `sha256` 等於目前嵌入文字(含分類名與項目標題前綴)的雜湊。
模型或維度不同 → 全部段落都不是最新(整份過期)。段落已不存在的列被忽略,下次寫入時丟掉。

項目狀態(對外):`queued`/`running`(在索引工作佇列中)> `failed`(`item_index.error_code` 有值)>
`stale`(沒有 `item_index` 列、切段版本或來源指紋不同、或任一段不是最新)> `ready`。
全域狀態另報 `missing`(向量檔缺)、`stale`(說明檔壞掉或與矩陣不符)與 `model_changed`(模型/維度不同)。
"""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.pricing import EMBEDDING_DIMS
from app.models import Category, Item, ItemIndex, Segment
from app.services import settings as settings_service
from app.services.documents.recognition import store
from app.services.index import vector_store
from app.services.index.embed_text import document_text, text_sha256
from app.services.index.segments import (
    ERROR_SOURCE_MISSING,
    ERROR_SOURCE_UNREADABLE,
    needs_resegment,
)
from app.services.index.vector_store import LoadResult, Missing, Stale, VectorSet

ItemStateName = Literal["queued", "running", "failed", "stale", "ready"]
GlobalStateName = Literal["ok", "missing", "stale", "model_changed"]

STALE_TEXT = "索引過期,需重算"


@dataclass(frozen=True)
class SegmentInfo:
    id: int
    item_id: int
    text: str
    embed_text: str
    sha256: str
    fresh: bool


@dataclass
class ItemInfo:
    id: int
    title: str
    category_id: int
    category_name: str
    state: ItemStateName
    reason: str | None
    # 讀得到來源、來源指紋與切段版本都是最新:這樣的項目才處理、fresh 的段落才可參與檢索。
    # 上一次補算因金鑰、額度、網路失敗的項目仍然 usable:它的段落沒變,重試就會補上。
    usable: bool
    segments: list[SegmentInfo] = field(default_factory=list)
    # PDF 還沒有任何段落、而且有頁在等辨識(或辨識失敗):問答計入未納入。
    awaiting_text: bool = False


@dataclass
class Analysis:
    global_state: GlobalStateName
    global_reason: str | None
    vectors: LoadResult
    model: str
    items: dict[int, ItemInfo]

    def stale_segments(self, item_ids: Collection[int]) -> list[SegmentInfo]:
        return [s for i in item_ids if i in self.items for s in self.items[i].segments if not s.fresh]


# --- 向量集的快取:以寫入次數與檔案狀態當版本(使用者在檔案總管刪了 .index 也看得到) ---

_cache: tuple[tuple[object, ...], LoadResult] | None = None


def _stat_key(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def cached_load() -> LoadResult:
    global _cache
    folder = vector_store.vectors_dir()
    key: tuple[object, ...] = (
        str(folder),
        vector_store.write_generation(),
        _stat_key(folder / vector_store.NPY_NAME),
        _stat_key(folder / vector_store.JSON_NAME),
    )
    if _cache is not None and _cache[0] == key:
        return _cache[1]
    result = vector_store.load()
    _cache = (key, result)
    return result


def reset_caches() -> None:
    global _cache
    _cache = None


# --- 分析 ---


def _item_state(
    item: Item,
    index_row: ItemIndex | None,
    segments: list[SegmentInfo],
    queued: Collection[int],
    running: Collection[int],
    global_state: GlobalStateName,
) -> tuple[ItemStateName, str | None, bool]:
    failed = index_row is not None and index_row.error_code is not None
    outdated = needs_resegment(item, index_row)
    source_broken = index_row is not None and index_row.error_code in (
        ERROR_SOURCE_MISSING,
        ERROR_SOURCE_UNREADABLE,
    )
    usable = not source_broken and not outdated
    if item.id in running:
        return "running", None, usable
    if item.id in queued:
        return "queued", None, usable
    if failed and index_row is not None:
        return "failed", index_row.error_message or index_row.error_code, usable
    if outdated:
        return "stale", STALE_TEXT, usable
    if any(not s.fresh for s in segments):
        reason = {
            "missing": "尚未建立索引",
            "model_changed": "嵌入模型已更換," + STALE_TEXT,
        }.get(global_state, STALE_TEXT)
        return "stale", reason, usable
    return "ready", None, usable


async def analyze(
    db: AsyncSession, queued: Collection[int] = (), running: Collection[int] = ()
) -> Analysis:
    models = await settings_service.get_models(db)
    model, dims = models.embedding_model, EMBEDDING_DIMS
    vectors = cached_load()

    global_state: GlobalStateName = "ok"
    global_reason: str | None = None
    row_hashes: dict[int, str] = {}
    if isinstance(vectors, VectorSet):
        if vectors.model != model:
            global_state = "model_changed"
            global_reason = f"嵌入模型已從 {vectors.model} 換成 {model},{STALE_TEXT}"
        elif vectors.dims != dims:
            global_state = "model_changed"
            global_reason = f"向量維度已從 {vectors.dims} 換成 {dims},{STALE_TEXT}"
        else:
            row_hashes = {r.segment_id: r.sha256 for r in vectors.rows}
    elif isinstance(vectors, Stale):
        global_state, global_reason = "stale", f"{STALE_TEXT}:{vectors.reason}"
    else:
        assert isinstance(vectors, Missing)
        global_state = "missing"
        global_reason = "尚未建立索引(缺少 " + "、".join(vectors.files) + ")"

    categories = {c.id: c.name for c in (await db.execute(select(Category))).scalars()}
    items = list((await db.execute(select(Item).order_by(Item.id))).scalars())
    index_rows = {r.item_id: r for r in (await db.execute(select(ItemIndex))).scalars()}
    by_item: dict[int, list[Segment]] = defaultdict(list)
    for seg in (await db.execute(select(Segment).order_by(Segment.item_id, Segment.seq))).scalars():
        by_item[seg.item_id].append(seg)

    unfinished = await store.unfinished_item_ids(db)
    infos: dict[int, ItemInfo] = {}
    for item in items:
        category_name = categories.get(item.category_id, "")
        segments: list[SegmentInfo] = []
        for seg in by_item.get(item.id, []):
            embed = document_text(category_name, item.title, seg.text)
            sha = text_sha256(embed)
            segments.append(SegmentInfo(seg.id, item.id, seg.text, embed, sha, row_hashes.get(seg.id) == sha))
        state, reason, usable = _item_state(
            item, index_rows.get(item.id), segments, queued, running, global_state
        )
        infos[item.id] = ItemInfo(
            item.id, item.title, item.category_id, category_name, state, reason, usable, segments,
            awaiting_text=item.doc_type == "pdf" and not segments and item.id in unfinished,
        )

    if global_state == "missing" and not items:
        global_state, global_reason = "ok", None  # 還沒有任何項目:沒有索引是正常的
    return Analysis(global_state, global_reason, vectors, model, infos)


def candidate_segment_ids(analysis: Analysis, category_ids: Collection[int] | None) -> set[int]:
    """所選分類(None = 全部)內、向量最新且所屬項目可用的段落 id。先算候選、再排名。

    索引中(running)與排隊中(queued)的項目不參與檢索(段落正在變動),由呼叫端計入「未納入」。
    """
    ids: set[int] = set()
    for info in analysis.items.values():
        if category_ids is not None and info.category_id not in category_ids:
            continue
        if info.usable and info.state not in ("running", "queued"):
            ids.update(s.id for s in info.segments if s.fresh)
    return ids
