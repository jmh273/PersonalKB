"""索引工作(design D6):行程內單一工作者,背景切段並補算向量。

- `kick(item_ids)`:把項目加進待辦集合;沒有工作在跑就啟動一個。**不等待**,呼叫端立即返回。
  工作跑完若待辦集合又有新項目,接著跑(同一時間只有一個)。
- 每輪:① 對項目重切段(本機運算、不花錢;讀不到來源 → `source_missing`)② 嵌入模型/維度與現有向量不同,
  或向量集損壞 → **自動工作不算向量**(那代表全部段落重算,是使用者沒預期的花費),項目維持 stale
  ③ 收集不是最新的段落,每批 100 段經閘道算向量,`network`/`server` 最多嘗試 3 次(第 n 次失敗後等 2n 秒)
  ④ 新矩陣 = 舊向量集中仍有效的列 + 新算的列,一次 `write_replace`(寫入只在全部完成後做一次)
  ⑤ 成功 → 清掉這些項目的 error;閘道失敗 → 這些項目記 error,已算好的向量不寫入。
- `rebuild()`(「重算索引」):範圍 = 全部項目,以目前設定為準;`estimate()` 只切段與數字元、不呼叫 Gemini。
- 待辦不持久化:能從資料庫重新推得(沒有 `item_index` 或狀態非 ready 的項目),中途結束最多是使用者再按一次。
"""

import asyncio
import math
import sys
import traceback
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.llm.deps import get_gateway
from app.llm.errors import LlmError
from app.llm.pricing import EMBEDDING_DIMS, compute_cost
from app.models import Item, ItemIndex
from app.services import settings as settings_service
from app.services import usage as usage_service
from app.services.documents.recognition import active
from app.services.index import segments as segments_service
from app.services.index import state, vector_store
from app.services.index.state import Analysis, SegmentInfo
from app.services.index.vector_store import VectorRow, VectorSet, VectorStoreError

BATCH_SIZE = 100
MAX_ATTEMPTS = 3
RETRY_BASE_DELAY_S = 2.0
# 估計 token = 字元數 × 1.0(探索文件 §4.3「中文每字約 1 token」推估,🟡 未量測;ReplyMocs 實測 0.85 但那是法規語料)。
ESTIMATED_TOKENS_PER_CHAR = 1.0
KEY_FAILURE_CODES = ("no_key", "invalid_key", "key_unreadable")
ERROR_WRITE_FAILED = "write_failed"
ERROR_INTERNAL = "internal"

SleepFn = Callable[[float], Awaitable[object]]
# 測試注入 0 秒:`monkeypatch.setattr(jobs, "retry_sleep", no_sleep)`
retry_sleep: SleepFn = asyncio.sleep


class JobBusyError(Exception):
    """已有索引工作進行中。"""


@dataclass(frozen=True)
class JobStatus:
    running: bool
    done: int
    total: int


@dataclass(frozen=True)
class Estimate:
    segments: int
    chars: int
    tokens: int
    model: str
    cost_usd: float | None


_pending: set[int] = set()
_running: set[int] = set()
_task: "asyncio.Task[None] | None" = None
_rebuild_pending = False
_done = 0
_total = 0


def reset() -> None:
    """測試用:清掉行程內狀態(上一個測試的事件迴圈已關閉,工作隨之消失)。"""
    global _task, _rebuild_pending, _done, _total
    _pending.clear()
    _running.clear()
    _task = None
    _rebuild_pending = False
    _done = _total = 0


def is_running() -> bool:
    return (_task is not None and not _task.done()) or bool(_pending)


def status() -> JobStatus:
    return JobStatus(is_running(), _done, _total)


def queue_snapshot() -> tuple[set[int], set[int]]:
    """(佇列中的項目, 正在處理的項目),給 `state.analyze` 判定 queued/running。

    辨識中的 PDF(使用中集合)也算排隊中:辨識結束後才索引。`is_running()` 不含它們。
    """
    return set(_pending) | active.snapshot(), set(_running)


def _ensure_worker() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_work_loop())


def kick(item_ids: Collection[int]) -> None:
    """匯入、更新、移動、分類改名後呼叫。立即返回;背景切段並補算過期的向量。"""
    ids = {int(i) for i in item_ids}
    if not ids:
        return
    _pending.update(ids)
    _ensure_worker()


def rebuild() -> None:
    """「重算索引」:全部項目,以目前設定為準。已有工作 → JobBusyError。"""
    global _rebuild_pending
    if is_running():
        raise JobBusyError("已有索引工作進行中,請等它完成。")
    _rebuild_pending = True
    _ensure_worker()


async def wait_idle() -> None:
    """測試用:等到沒有工作、沒有待辦;背景工作的未預期例外在這裡重新丟出。"""
    while is_running():
        if _task is not None and not _task.done():
            await _task
        else:
            await asyncio.sleep(0)


async def _work_loop() -> None:
    global _rebuild_pending
    while _pending or _rebuild_pending:
        rebuilding = _rebuild_pending
        _rebuild_pending = False
        batch = set(await _all_item_ids()) if rebuilding else set(_pending)
        _pending.difference_update(batch)
        batch -= active.snapshot()  # 辨識中的不切段、不算向量;它們離開時自己觸發
        _running.clear()
        _running.update(batch)
        try:
            await _run_round(batch, rebuild=rebuilding)
        except AssertionError:
            raise  # 程式缺陷(含測試守門)不吞掉
        except Exception:  # noqa: BLE001 - 背景工作不因一輪失敗而整個停擺
            print("[index job] unexpected error:\n" + traceback.format_exc(), file=sys.stderr)
            await _mark_failed(batch, ERROR_INTERNAL, "索引工作發生未預期的錯誤,請再試一次。")
        finally:
            _running.clear()
    global _done, _total
    _done = _total = 0


async def _all_item_ids() -> list[int]:
    async with async_session_factory() as db:
        return list((await db.execute(select(Item.id))).scalars())


async def _mark_failed(item_ids: Collection[int], code: str, message: str) -> None:
    async with async_session_factory() as db:
        for item_id in item_ids:
            row = await db.get(ItemIndex, item_id)
            if row is not None:
                row.error_code, row.error_message = code, message
        await db.commit()


async def _clear_errors(db: AsyncSession, item_ids: Collection[int]) -> None:
    for item_id in item_ids:
        row = await db.get(ItemIndex, item_id)
        if row is not None and row.error_code is not None:
            row.error_code = row.error_message = None
    await db.commit()


async def _resegment(item_ids: Collection[int]) -> None:
    async with async_session_factory() as db:
        for item_id in sorted(item_ids):
            await segments_service.ensure_segments(db, item_id, verify_source=True)


async def _embed_with_retry(texts: list[str]) -> list[list[float]]:
    gateway = get_gateway()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return (await gateway.embed(usage_service.PURPOSE_INDEX_EMBEDDING, texts)).vectors
        except LlmError as exc:
            if exc.code not in ("network", "server") or attempt == MAX_ATTEMPTS:
                raise
            await retry_sleep(RETRY_BASE_DELAY_S * attempt)
    raise AssertionError("unreachable")


def _kept_rows(analysis: Analysis) -> tuple[list[VectorRow], list[int]]:
    """舊向量集中仍有效的列(段落仍存在且雜湊相符),與它們在舊矩陣中的列號。"""
    vectors = analysis.vectors
    if not isinstance(vectors, VectorSet) or vectors.model != analysis.model or vectors.dims != EMBEDDING_DIMS:
        return [], []
    fresh = {s.id: s.sha256 for info in analysis.items.values() for s in info.segments if s.fresh}
    rows: list[VectorRow] = []
    positions: list[int] = []
    for position, row in enumerate(vectors.rows):
        if fresh.get(row.segment_id) == row.sha256:
            rows.append(row)
            positions.append(position)
    return rows, positions


async def _run_round(item_ids: Collection[int], *, rebuild: bool) -> None:
    global _done, _total
    await _resegment(item_ids)
    async with async_session_factory() as db:
        analysis = await state.analyze(db)
    if not rebuild and analysis.global_state in ("model_changed", "stale"):
        return  # 自動工作不算向量:項目維持 stale,全域顯示需要重算
    scope = [i for i in item_ids if i in analysis.items and analysis.items[i].usable]
    targets = analysis.stale_segments(scope)
    if not targets:
        async with async_session_factory() as db:
            await _clear_errors(db, scope)
        return
    _done, _total = 0, len(targets)
    try:
        new_vectors = await _embed_all(targets)
        _write(analysis, targets, new_vectors)
    except LlmError as exc:
        await _mark_failed(scope, exc.code, exc.message)
        return
    except VectorStoreError as exc:
        await _mark_failed(scope, ERROR_WRITE_FAILED, str(exc))
        return
    async with async_session_factory() as db:
        await _clear_errors(db, scope)


async def _embed_all(targets: list[SegmentInfo]) -> list[list[float]]:
    global _done
    out: list[list[float]] = []
    for start in range(0, len(targets), BATCH_SIZE):
        chunk = targets[start : start + BATCH_SIZE]
        out.extend(await _embed_with_retry([s.embed_text for s in chunk]))
        _done += len(chunk)
    return out


def _write(analysis: Analysis, targets: list[SegmentInfo], new_vectors: list[list[float]]) -> None:
    kept_rows, positions = _kept_rows(analysis)
    parts: list[np.ndarray[tuple[int, ...], np.dtype[np.float32]]] = []
    if kept_rows and isinstance(analysis.vectors, VectorSet):
        parts.append(analysis.vectors.matrix[positions].astype(np.float32))
    parts.append(np.asarray(new_vectors, dtype=np.float32).reshape(len(targets), EMBEDDING_DIMS))
    rows = [*kept_rows, *(VectorRow(s.id, s.sha256) for s in targets)]
    vector_store.write_replace(rows, np.vstack(parts), analysis.model, EMBEDDING_DIMS)


# --- 預估與金鑰補救 ---


async def estimate() -> Estimate:
    """要算的段數、字元數、估計 token 與費用;只切段與數字元,不呼叫 Gemini。範圍 = 全部項目。"""
    item_ids = sorted(set(await _all_item_ids()) - active.snapshot())
    await _resegment(item_ids)
    async with async_session_factory() as db:
        analysis = await state.analyze(db)
        models = await settings_service.get_models(db)
    targets = analysis.stale_segments([i for i in item_ids if analysis.items[i].usable])
    chars = sum(len(s.embed_text) for s in targets)
    tokens = math.ceil(chars * ESTIMATED_TOKENS_PER_CHAR)
    cost = compute_cost(models.price_of(analysis.model), tokens, 0, 0)
    return Estimate(len(targets), chars, tokens, analysis.model, cost)


async def key_failure_item_ids(db: AsyncSession) -> list[int]:
    rows = await db.execute(select(ItemIndex.item_id).where(ItemIndex.error_code.in_(KEY_FAILURE_CODES)))
    return list(rows.scalars())
