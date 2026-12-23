"""問答協調(design D9、D10):範圍過濾 → 兩路檢索 → RRF 合併 → 依據帳 → Gemini 生成 → 出處驗證 → 組出處。

不碰 HTTP:輸入無效丟 `InvalidInputError`、範圍內沒有可用段落丟 `AskUnavailableError`,Gemini 失敗丟
`LlmError`,由 router 對應成 HTTP 狀態。接續提問時前文只用於改寫問題(`rewrite`),回答生成不帶任何先前的問答。
常數是起點(🟡 未量測,用真實資料問過再調):`ROUTE_TOP` 每路取前幾名、`LEDGER_SIZE` 依據帳段數
(探索文件「8～12 段」取中間)、`EXCERPT_CHARS` 出處摘錄長度。
"""

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal, cast

import numpy as np
import numpy.typing as npt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway, sum_costs
from app.models import Category, Conversation, ConversationTurn, Item, Segment
from app.services import settings as settings_service
from app.services import usage as usage_service
from app.services.index import jobs, state
from app.services.index.bigram import Bm25Index, Doc
from app.services.index.embed_text import query_text
from app.services.index.fusion import RESERVED_PER_ROUTE, RRF_K, rrf_merge
from app.services.index.segments import segments_generation
from app.services.index.vector_store import VectorSet
from app.services.library.errors import InvalidInputError
from app.services.qa import citations, conversations, ledger, rewrite

ROUTE_TOP = 50
LEDGER_SIZE = 10
EXCERPT_CHARS = 120


class AskUnavailableError(Exception):
    """範圍內沒有可用段落(沒有資料、索引過期或尚未建立);訊息是給使用者看的原因。"""


@dataclass(frozen=True)
class Source:
    code: int
    item_id: int
    title: str
    category_name: str
    timed: bool
    start_ms: int | None
    end_ms: int | None
    excerpt: str
    # 文件位置(錄音為 None):`kind` 區分錄音與文件,其餘依格式有值。
    kind: Literal["recording", "document"] = "recording"
    doc_type: Literal["pdf", "docx", "txt", "md"] | None = None
    page: int | None = None
    heading_path: list[str] | None = None
    line_from: int | None = None
    line_to: int | None = None


@dataclass(frozen=True)
class AskOutcome:
    status: Literal["answered", "not_found", "blocked"]
    answer: str | None
    reason: str | None
    sources: list[Source]
    excluded_items: int
    cost_usd: float | None
    conversation_id: int
    turn: ConversationTurn


# --- 檢索用的快取:BM25 以(段落表變更次數 + 項目標題)當版本;float32 矩陣以向量集物件當版本 ---

_bm25_cache: tuple[tuple[object, ...], Bm25Index] | None = None
_matrix_cache: tuple[VectorSet, npt.NDArray[np.float32]] | None = None


def reset_caches() -> None:
    global _bm25_cache, _matrix_cache
    _bm25_cache = None
    _matrix_cache = None


def _bm25_for(analysis: state.Analysis) -> Bm25Index:
    global _bm25_cache
    key: tuple[object, ...] = (
        segments_generation(),
        tuple(sorted((i.id, i.title) for i in analysis.items.values())),
        tuple(sorted(s.id for i in analysis.items.values() for s in i.segments)),
    )
    if _bm25_cache is not None and _bm25_cache[0] == key:
        return _bm25_cache[1]
    docs = [Doc(s.id, info.title, s.text) for info in analysis.items.values() for s in info.segments]
    index = Bm25Index(docs)
    _bm25_cache = (key, index)
    return index


def _float32(vectors: VectorSet) -> npt.NDArray[np.float32]:
    global _matrix_cache
    if _matrix_cache is None or _matrix_cache[0] is not vectors:
        _matrix_cache = (vectors, vectors.matrix.astype(np.float32))
    return _matrix_cache[1]


def _vector_ranking(
    vectors: VectorSet, query: Sequence[float], candidates: Collection[int]
) -> list[int]:
    """內積排名,只計候選段落(向量已 L2 正規化,內積即餘弦)。同分以段落 id 小者在前。"""
    positions = [i for i, row in enumerate(vectors.rows) if row.segment_id in candidates]
    if not positions:
        return []
    scores = _float32(vectors)[positions] @ np.asarray(query, dtype=np.float32)
    ranked = sorted(
        zip((vectors.rows[p].segment_id for p in positions), scores.tolist(), strict=True),
        key=lambda pair: (-pair[1], pair[0]),
    )
    return [segment_id for segment_id, _score in ranked[:ROUTE_TOP]]


def _unavailable_reason(analysis: state.Analysis) -> str:
    if analysis.global_state == "missing":
        return "尚未建立索引,請到「設定」頁按「重算索引」。"
    return "索引過期,需重算:請到「設定」頁按「重算索引」。"


async def _raise_if_key_unusable(db: AsyncSession) -> None:
    """沒有可用候選時先看金鑰:沒金鑰就不可能有索引,原因與閘道沒金鑰時同一句、同一狀態碼(D11、D14)。"""
    state_name = (await settings_service.key_status(db)).state
    if state_name == "unset":
        raise LlmError("no_key")
    if state_name == "unreadable":
        raise LlmError("key_unreadable")


async def _items_by_id(db: AsyncSession, ids: Collection[int]) -> dict[int, Item]:
    rows = await db.execute(select(Item).where(Item.id.in_(ids)))
    return {i.id: i for i in rows.scalars()}


def _doc_type(raw: str | None) -> Literal["pdf", "docx", "txt", "md"] | None:
    return cast(Literal["pdf", "docx", "txt", "md"], raw) if raw is not None else None


def _heading_path(raw: str | None) -> list[str] | None:
    return None if raw is None else [str(part) for part in json.loads(raw)]


async def _segments_by_id(db: AsyncSession, ids: Collection[int]) -> dict[int, Segment]:
    rows = await db.execute(select(Segment).where(Segment.id.in_(ids)))
    return {s.id: s for s in rows.scalars()}


def _excerpt(text: str) -> str:
    flat = text.replace("\n", " ")
    return flat if len(flat) <= EXCERPT_CHARS else flat[:EXCERPT_CHARS] + "…"


async def ask(
    db: AsyncSession,
    gateway: LlmGateway,
    question: str,
    category_ids: Sequence[int] | None,
    conversation_id: int | None = None,
) -> AskOutcome:
    question = question.strip()
    if not question:
        raise InvalidInputError("問題不可為空")
    if category_ids is not None and len(category_ids) == 0:
        raise InvalidInputError("請至少選擇一個分類")
    scope = None if category_ids is None else set(category_ids)
    # 對話不存在 → NotFoundError,此時還沒呼叫 Gemini。
    history = (
        await conversations.recent_history(db, conversation_id, rewrite.HISTORY_TURNS)
        if conversation_id is not None
        else []
    )

    queued, running = jobs.queue_snapshot()
    analysis = await state.analyze(db, queued=queued, running=running)
    in_scope = [i for i in analysis.items.values() if scope is None or i.category_id in scope]
    if not in_scope:
        raise AskUnavailableError("所選分類裡沒有資料。")
    candidates = state.candidate_segment_ids(analysis, scope)
    if not candidates:
        await _raise_if_key_unusable(db)
        if any(i.state in ("running", "queued") for i in in_scope):
            raise AskUnavailableError("索引進行中,請稍候再問。")
        if any(i.awaiting_text for i in in_scope):
            raise AskUnavailableError("這些文件還沒有辨識出文字,請先完成 PDF 文字辨識。")
        raise AskUnavailableError(_unavailable_reason(analysis))
    excluded = sum(1 for i in in_scope if i.state != "ready" or i.awaiting_text)

    # 範圍檢查已過才改寫:範圍內沒資料時連改寫的錢都不花。有前文才改寫,新對話第一題不改寫。
    rewritten = await rewrite.rewrite(gateway, history, question) if history else None
    search_question = rewritten.query if rewritten is not None else question

    # 全部候選都來自 fresh 的向量集,所以這裡一定是 VectorSet。
    vectors = analysis.vectors
    assert isinstance(vectors, VectorSet)

    embedded = await gateway.embed(usage_service.PURPOSE_QUERY_EMBEDDING, [query_text(search_question)])
    literal = [sid for sid, _score in _bm25_for(analysis).search(search_question, candidates, ROUTE_TOP)]
    semantic = _vector_ranking(vectors, embedded.vectors[0], candidates)
    merged = rrf_merge(literal, semantic, LEDGER_SIZE, RRF_K, RESERVED_PER_ROUTE)

    by_segment = {s.id: (info, s) for info in analysis.items.values() for s in info.segments}
    rows = await _segments_by_id(db, [sid for sid, _score in merged])
    items = await _items_by_id(db, {by_segment[sid][0].id for sid, _score in merged})
    entries: list[ledger.LedgerEntry] = []
    for code, (segment_id, _score) in enumerate(merged, start=1):
        info, seg = by_segment[segment_id]
        row = rows[segment_id]
        is_document = items[info.id].kind == "document"
        entries.append(
            ledger.LedgerEntry(
                code=code,
                segment_id=segment_id,
                item_id=info.id,
                title=info.title,
                category_name=info.category_name,
                timed=row.start_ms is not None,
                start_ms=row.start_ms,
                end_ms=row.end_ms,
                text=seg.text,
                kind="document" if is_document else "recording",
                doc_type=items[info.id].doc_type if is_document else None,
                page=row.page,
                heading_path=_heading_path(row.heading_path),
                line_from=row.line_from,
                line_to=row.line_to,
            )
        )

    generated = await gateway.generate_json(
        usage_service.PURPOSE_ANSWER,
        ledger.SYSTEM_PROMPT,
        ledger.build_prompt(search_question, entries),
        ledger.RESPONSE_SCHEMA,
    )
    found, answer = generated.data.get("found"), generated.data.get("answer")
    if not isinstance(found, bool) or not isinstance(answer, str):
        error = LlmError("bad_response", "Gemini 回傳的 JSON 缺少 found 或 answer,請再試一次。")
        error.cost_usd = generated.usage.cost_usd
        raise error
    costs = [embedded.usage.cost_usd, generated.usage.cost_usd]
    if rewritten is not None:
        costs.insert(0, rewritten.cost_usd)
    cost = sum_costs(costs)

    verdict = citations.verify(found, answer, len(entries))
    sources = _cited_sources(verdict, entries)
    conversation, turn = await _save_turn(
        db, conversation_id, question, rewritten, category_ids, verdict, sources, excluded, cost
    )
    return AskOutcome(
        verdict.status, verdict.answer, verdict.reason, sources, excluded, cost, conversation.id, turn
    )


def _cited_sources(verdict: citations.Verdict, entries: list[ledger.LedgerEntry]) -> list[Source]:
    """answered 才有出處:被引用的代號依第一次出現的順序。"""
    sources: list[Source] = []
    if verdict.status != "answered":
        return sources
    for code in verdict.cited:
        entry = entries[code - 1]
        sources.append(
            Source(
                code=code,
                item_id=entry.item_id,
                title=entry.title,
                category_name=entry.category_name,
                timed=entry.timed,
                start_ms=entry.start_ms if entry.timed else None,
                end_ms=entry.end_ms if entry.timed else None,
                excerpt=_excerpt(entry.text),
                kind="document" if entry.kind == "document" else "recording",
                doc_type=_doc_type(entry.doc_type),
                page=entry.page,
                heading_path=entry.heading_path,
                line_from=entry.line_from,
                line_to=entry.line_to,
            )
        )
    return sources


async def _save_turn(
    db: AsyncSession,
    conversation_id: int | None,
    question: str,
    rewritten: rewrite.RewriteOutcome | None,
    category_ids: Sequence[int] | None,
    verdict: citations.Verdict,
    sources: list[Source],
    excluded: int,
    cost: float | None,
) -> tuple[Conversation, ConversationTurn]:
    return await conversations.append_turn(
        db,
        conversation_id,
        conversations.TurnData(
            question=question,
            standalone_question=rewritten.standalone if rewritten else None,
            rewrite_fallback=rewritten.fallback if rewritten else False,
            category_ids=None if category_ids is None else list(category_ids),
            category_names=await _category_names(db, category_ids),
            status=verdict.status,
            answer=verdict.answer,
            reason=verdict.reason,
            excluded_items=excluded,
            cost_usd=cost,
            sources=[_snapshot(s) for s in sources],
        ),
    )


async def _category_names(db: AsyncSession, category_ids: Sequence[int] | None) -> list[str] | None:
    """範圍的分類名快照(依傳入順序);None = 全部。"""
    if category_ids is None:
        return None
    rows = await db.execute(select(Category.id, Category.name).where(Category.id.in_(category_ids)))
    names = {cid: name for cid, name in rows.all()}
    return [names[cid] for cid in category_ids if cid in names]


def _snapshot(source: Source) -> conversations.SourceData:
    return conversations.SourceData(
        code=source.code,
        item_id=source.item_id,
        title=source.title,
        category_name=source.category_name,
        kind=source.kind,
        doc_type=source.doc_type,
        timed=source.timed,
        start_ms=source.start_ms,
        end_ms=source.end_ms,
        page=source.page,
        heading_path=source.heading_path,
        line_from=source.line_from,
        line_to=source.line_to,
        excerpt=source.excerpt,
    )
