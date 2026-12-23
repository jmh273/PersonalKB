"""背景辨識(pdf-ocr D7、D9~D11):行程內單一 supervisor task,一次處理一頁。

待辦由資料庫推得(`status` 為 `pending`),記憶體只記項目順序與優先的單頁;每頁存一次,中途結束下次接著做。
取頁順序:優先單頁 → 目前這份的下一頁 → 下一份。
🔴 `rendering` 是當機標記:算繪在主程式內,PDFium 遇到壞檔可能讓程式直接結束;啟動時看到它就標失敗、不重試。
🔴 寫回結果的條件是「頁的 `revision` 沒變、沒有被修正、原檔雜湊沒變」:使用者的任何動作都讓舊結果作廢。
🔴 排程的每個查詢結果都可能在 `await` 期間過期:`enqueue` 遞增 `_signal`,要依查到的結果移出佇列、停下或
結束工作之前比對它,最後一次比對到動作之間不可有 `await`。
辨識工作不拿 `kb_lock`。
"""

import asyncio
import hashlib
import sys
import traceback
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from PIL import Image
from sqlalchemy import CursorResult, exists, select, update

from app.database import async_session_factory
from app.models import Category, DocPage, Item, PdfDocument
from app.services.documents import page_text, pdf_render
from app.services.documents.page_numbers import choose_page_number, remove_page_number
from app.services.documents.page_rotation import choose_rotation, needs_rotation_probe
from app.services.documents.recognition import active, plan, store
from app.services.index import doc_segmenter, jobs
from app.services.library import layout
from app.services.ocr import service as ocr
from app.services.ocr.protocol import OcrPage

POLL_S = 5.0  # 等元件時多久看一次(手動解壓沒有事件可通知,一條路涵蓋兩種安裝)
BUSY_WAIT_S = 1.0  # 元件維護中、檔案暫時讀不到
MAX_ATTEMPTS = 2  # 同一頁
MAX_START_FAILURES = 2  # 元件起不來:連續幾次就全部停下
MAX_READ_FAILURES = 3

STOP_START_FAILED = "start_failed"
STOP_FILE_REPLACED = "file_replaced"
STOP_FILE_MISSING = "file_missing"
ERROR_RENDER = "render"
ERROR_INTERRUPTED = "interrupted"

FAILURE_REASONS = {
    "timeout": "辨識逾時",
    "crashed": "辨識元件意外結束",
    "bad_image": "辨識元件無法處理這一頁的圖片",
    ERROR_RENDER: "這一頁無法轉成圖片",
    ERROR_INTERRUPTED: "上次處理這一頁時程式異常結束",
}
FAILURE_DEFAULT = "辨識元件回報錯誤"

SleepFn = Callable[[float], Awaitable[object]]
sleep: SleepFn = asyncio.sleep  # 測試可換掉


@dataclass(frozen=True)
class _Job:
    item_id: int
    pdf_page: int
    revision: int
    rotation: int  # 手動角度;自動判斷時為 0
    manual: bool
    file_sha256: str
    path: Path


_queue: list[int] = []
_priority: deque[tuple[int, int]] = deque()
_stopped: dict[int, str] = {}
_attempts: dict[tuple[int, int], int] = {}
_files: dict[int, tuple[str, bytes]] = {}
_start_failures = 0
_start_failed = False
_seen_gone = False  # 因無法啟動而停下後,看過元件不可用(換過了)
_task: "asyncio.Task[None] | None" = None
_parked = False  # 在等元件
_current: int | None = None
_marked: tuple[int, int] | None = None  # 這一刻掛著 `rendering` 的頁
_signal = 0  # 每次 `enqueue` 加一:在它之前查到的結果不可再拿來移出佇列或結束工作


def reset() -> None:
    """測試用:清掉行程內狀態(模擬重新啟動;上一個事件迴圈的工作隨之消失)。"""
    global _task, _parked, _current, _marked, _start_failures, _start_failed, _seen_gone
    _queue.clear()
    _priority.clear()
    _stopped.clear()
    _attempts.clear()
    _files.clear()
    active.clear()
    _task = None
    _parked = False
    _current = _marked = None
    _start_failures = 0
    _start_failed = _seen_gone = False


def current_item() -> int | None:
    return _current


def stop_reason(item_id: int) -> str | None:
    if _start_failed:
        found = _watch()
        if found.available or found.code == "maintenance":
            return STOP_START_FAILED
    return _stopped.get(item_id)


def _watch() -> ocr.Availability:
    """停下期間看元件:任何人看到它不可用都記下來,之後變回可用就自動接著做。"""
    global _seen_gone
    found = ocr.availability()
    if not found.available:
        _seen_gone = True
    return found


def enqueue(item_id: int, *, priority_page: int | None = None) -> None:
    """把一份 PDF 排進辨識(已經在裡面就只登記優先頁)。不等待。

    停下的項目不收:停下狀態維持到使用者要求再試(`retry`)或原檔換過(`forget`)。
    """
    global _signal
    if item_id in _stopped:
        return
    _signal += 1
    if priority_page is not None:
        _priority.append((item_id, priority_page))
    if item_id not in _queue:
        _queue.append(item_id)
    found = ocr.availability()
    if not _start_failed and (found.available or found.code == "maintenance"):
        active.add(item_id)  # 排隊中:索引工作先跳過它,辨識結束後一次做
    _ensure_task()


def forget(item_id: int) -> None:
    """原檔換過或項目是新的:丟掉這個 id 先前的停下原因與快取。"""
    _stopped.pop(item_id, None)
    _files.pop(item_id, None)
    for key in [k for k in _attempts if k[0] == item_id]:
        del _attempts[key]


def retry(item_id: int) -> None:
    """使用者要求再試:解除停下的狀態,重新排進去。"""
    global _start_failed, _start_failures, _task
    if _start_failed and _task is not None:
        _task.cancel()  # 停下時它只在睡覺:換一個新的,不必等下一次輪詢
        _task = None
    _start_failed = False
    _start_failures = 0
    _stopped.pop(item_id, None)
    for key in [k for k in _attempts if k[0] == item_id]:
        del _attempts[key]
    pending = list(_queue)
    enqueue(item_id)
    for other in pending:  # 元件無法啟動時一起停下的其他份
        enqueue(other)


def _ensure_task() -> None:
    global _task, _parked
    if _task is None or _task.done():
        _parked = False
        _task = asyncio.get_running_loop().create_task(_run())


async def wait_idle() -> None:
    """測試用:等到沒有可做的事(做完、全部停下,或在等元件);未預期的例外在這裡重新丟出。"""
    while _task is not None and not _task.done() and not _parked:
        await asyncio.sleep(0.005)
    if _task is not None and _task.done() and not _task.cancelled():
        _task.result()


async def recover() -> None:
    """啟動時:上次停在 `rendering` 的頁標為失敗,不自動重試(否則壞檔會讓程式永遠打不開)。"""
    async with store.pages_lock(), async_session_factory() as db:
        await db.execute(
            update(DocPage)
            .where(DocPage.status == "rendering")
            .values(status="failed", error_code=ERROR_INTERRUPTED, error_message=FAILURE_REASONS[ERROR_INTERRUPTED])
        )
        await db.commit()


async def resume() -> None:
    """啟動時:有待辨識頁的項目放回佇列(依加入順序)。"""
    async with async_session_factory() as db:
        item_ids = await store.pending_item_ids(db)
    for item_id in item_ids:
        enqueue(item_id)


async def replan_outdated() -> None:
    """啟動時:抽取規則改版的 PDF 重讀一次文字層(D3);讀不到的跳過,交給索引工作回報。"""
    async with async_session_factory() as db:
        query = select(PdfDocument.item_id).where(PdfDocument.plan_rule != doc_segmenter.PDF_SEGMENTER)
        item_ids = list((await db.execute(query)).scalars())
    for item_id in item_ids:
        try:
            await _replan(item_id)
        except Exception:  # noqa: BLE001 - 一份壞檔不影響其他份與啟動
            print("[recognition] replan failed:\n" + traceback.format_exc(), file=sys.stderr)


async def _replan(item_id: int) -> None:
    async with async_session_factory() as db:
        path = await _file_path(db, item_id)
        if path is None:
            return
        data = await asyncio.to_thread(path.read_bytes)
        await plan.reclassify(db, item_id, data)
        pending = await store.pending_item_ids(db)
    if item_id in pending:
        enqueue(item_id)


async def stop() -> None:
    """結束程式時:停下排程。正常結束不是當機,掛著的 `rendering` 放回 `pending`。"""
    global _task, _marked
    task, _task = _task, None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if _marked is not None:
        await _unmark(*_marked)
        _marked = None
    active.clear()


# --- 排程 ---


async def _run() -> None:
    while True:
        try:
            if not await _step():
                return
        except AssertionError:
            raise  # 程式缺陷(含測試守門)不吞掉
        except Exception:  # noqa: BLE001 - 例如資料庫忙碌:等一下再試,排程工作不因此死掉
            print("[recognition] scheduling error:\n" + traceback.format_exc(), file=sys.stderr)
            await sleep(BUSY_WAIT_S)


async def _step() -> bool:
    """做一步(一頁,或等一段時間);回傳 False = 沒有事可做,工作結束。"""
    global _parked, _marked, _start_failed, _seen_gone
    if _start_failed:
        await _await_replacement()
        return True
    if _marked is not None:  # 上一步沒能拿掉當機標記(寫入丟例外):此刻沒有在算繪,補做
        await _unmark(*_marked)
        _marked = None
    chosen = await _next_job()
    if chosen is None:
        return False
    found = ocr.availability()
    if not found.available and found.code != "maintenance":
        _suspend()
        _parked = True
        if found.code == "unsupported":
            return False  # 這個環境永遠不會有:不輪詢
        await sleep(POLL_S)
        return True
    _parked = False
    if not found.available:
        await sleep(BUSY_WAIT_S)
        return True
    for item_id in _queue:
        if item_id not in _stopped:
            active.add(item_id)
    await _handle(*chosen)
    if _start_failures >= MAX_START_FAILURES:
        _start_failed, _seen_gone = True, False
        _suspend()
    return True


async def _await_replacement() -> None:
    """停下期間工作不結束,只看元件;換過(不可用之後又可用)才解除。"""
    global _parked, _start_failed, _start_failures
    _parked = True
    if _watch().available and _seen_gone:
        _start_failed, _start_failures = False, 0
    else:
        await sleep(POLL_S)


async def _handle(item_id: int, pdf_page: int) -> None:
    global _current
    _current = item_id
    try:
        job = await _job(item_id, pdf_page)
        if job is not None:
            try:
                await _process(job)
            except AssertionError:
                raise
            except Exception:  # noqa: BLE001 - 一頁的意外不讓整個佇列停擺
                print("[recognition] unexpected error:\n" + traceback.format_exc(), file=sys.stderr)
                await _fail_unexpected(job)
    finally:
        _current = None


def _suspend() -> None:
    """全部離開使用中集合;曾在裡面的項目各索引一次(已辨識完的頁先能搜尋)。"""
    left = active.snapshot()
    active.clear()
    jobs.kick(left)


async def _leave(item_id: int) -> None:
    """一份的待辨識頁做完(或沒了):算位移、離開佇列、索引一次。期間有人 `enqueue` 就先不離開。"""
    seen = _signal  # 呼叫端剛比對過且中間沒有 await
    async with store.pages_lock(), async_session_factory() as db:
        await store.refresh_offset(db, item_id)
        await db.commit()
    if seen == _signal:
        _drop(item_id)


def _drop(item_id: int) -> None:
    if item_id in _queue:
        _queue.remove(item_id)
    _files.pop(item_id, None)
    active.discard(item_id)
    jobs.kick([item_id])


async def _pending_pages(item_id: int) -> list[int]:
    async with async_session_factory() as db:
        query = (
            select(DocPage.pdf_page)
            .where(DocPage.item_id == item_id, DocPage.status == "pending")
            .order_by(DocPage.pdf_page)
        )
        return list((await db.execute(query)).scalars())


async def _next_job() -> tuple[int, int] | None:
    while True:
        seen = _signal
        pending: dict[int, list[int]] = {}
        for item_id in list(_queue):
            pending[item_id] = await _pending_pages(item_id)
            if seen == _signal and not pending[item_id]:
                await _leave(item_id)
            if seen != _signal:
                break
        if seen == _signal:
            break
    # 從這裡到回傳沒有 await:佇列、優先頁與查到的結果是一致的
    while _priority:
        item_id, pdf_page = _priority[0]
        if item_id not in _stopped and pdf_page in pending.get(item_id, []):
            return item_id, pdf_page
        _priority.popleft()
    for item_id in _queue:
        if item_id not in _stopped and pending.get(item_id):
            return item_id, pending[item_id][0]
    return None


# --- 一頁 ---


async def _file_path(db: Any, item_id: int) -> Path | None:
    item = await db.get(Item, item_id, populate_existing=True)
    if item is None or not item.files:
        return None
    category = await db.get(Category, item.category_id)
    if category is None:
        return None
    return layout.item_file_path(category.name, item.title, item.files[0].role)


async def _job(item_id: int, pdf_page: int) -> _Job | None:
    async with store.pages_lock(), async_session_factory() as db:
        row = await store.page(db, item_id, pdf_page)
        found = await store.document(db, item_id)
        path = await _file_path(db, item_id)
    if row is None or found is None or path is None or row.status != "pending":
        return None
    rotation = row.rotation if row.rotation_manual else 0
    return _Job(item_id, pdf_page, row.revision, rotation, row.rotation_manual, found.file_sha256, path)


def _read_and_hash(path: Path) -> tuple[str, bytes]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), data


def _halt(item_id: int, reason: str) -> None:
    _stopped[item_id] = reason
    _drop(item_id)


async def _halt_unless_stale(job: _Job, reason: str) -> None:
    """停下之前重查:工作單開出後使用者可能剛更新、轉向或移動,那就放棄這次,下一輪照新的做。"""
    seen = _signal
    async with store.pages_lock(), async_session_factory() as db:
        row = await store.page(db, job.item_id, job.pdf_page)
        found = await store.document(db, job.item_id)
        path = await _file_path(db, job.item_id)
    stale = (
        row is None
        or found is None
        or row.revision != job.revision
        or found.file_sha256 != job.file_sha256
        or path != job.path
    )
    if stale or seen != _signal:
        _attempts.pop((job.item_id, 0), None)
        return
    _halt(job.item_id, reason)


async def _file_of(job: _Job) -> bytes | None:
    """每份開始時把原檔讀進記憶體並比對雜湊;之後不再碰檔案,移動、改名、刪除都不受影響。"""
    cached = _files.get(job.item_id)
    if cached is not None and cached[0] == job.file_sha256:
        return cached[1]
    try:
        actual, data = await asyncio.to_thread(_read_and_hash, job.path)
    except OSError:
        key = (job.item_id, 0)
        _attempts[key] = _attempts.get(key, 0) + 1
        if _attempts[key] >= MAX_READ_FAILURES:
            await _halt_unless_stale(job, STOP_FILE_MISSING)
        else:
            await sleep(BUSY_WAIT_S)  # 可能正好在移動
        return None
    if actual != job.file_sha256:
        await _halt_unless_stale(job, STOP_FILE_REPLACED)
        return None
    _files[job.item_id] = (actual, data)
    return data


async def _mark(job: _Job) -> bool:
    global _marked
    async with store.pages_lock(), async_session_factory() as db:
        result = await db.execute(
            update(DocPage)
            .where(
                DocPage.item_id == job.item_id,
                DocPage.pdf_page == job.pdf_page,
                DocPage.revision == job.revision,
                DocPage.status == "pending",
            )
            .values(status="rendering")
        )
        await db.commit()
    marked = bool(cast("CursorResult[Any]", result).rowcount)
    if marked:
        _marked = (job.item_id, job.pdf_page)
    return marked


async def _unmark(item_id: int, pdf_page: int) -> None:
    async with store.pages_lock(), async_session_factory() as db:
        await db.execute(
            update(DocPage)
            .where(DocPage.item_id == item_id, DocPage.pdf_page == pdf_page, DocPage.status == "rendering")
            .values(status="pending")
        )
        await db.commit()


async def _render(job: _Job, data: bytes) -> tuple[Image.Image, Image.Image]:
    """(0 度的圖, 手動角度的圖);沒有手動角度時兩者是同一張。"""
    upright = await pdf_render.render_page(data, job.pdf_page, pdf_render.OCR_DPI)
    if not job.rotation:
        return upright, upright
    return upright, await pdf_render.render_page(data, job.pdf_page, pdf_render.OCR_DPI, job.rotation)


async def _recognize(image: Image.Image) -> OcrPage:
    return await ocr.recognize(await asyncio.to_thread(pdf_render.encode_png, image))


async def _read_page(job: _Job, upright_image: Image.Image, body_image: Image.Image) -> tuple[OcrPage, OcrPage, int]:
    """(0 度結果, 正文結果, 正文角度)。"""
    upright = await _recognize(upright_image)
    if job.manual:
        body = await _recognize(body_image) if job.rotation else upright
        return upright, body, job.rotation
    if not needs_rotation_probe(upright.boxes):
        return upright, upright, 0
    # 試轉用同一張點陣圖轉出,不再進 PDFium
    results = {
        90: await _recognize(upright_image.transpose(Image.Transpose.ROTATE_270)),
        270: await _recognize(upright_image.transpose(Image.Transpose.ROTATE_90)),
    }
    chosen = choose_rotation({angle: found.boxes for angle, found in results.items()})
    return upright, results[chosen], chosen


async def _process(job: _Job) -> None:
    global _marked, _start_failures
    item_id, pdf_page = job.item_id, job.pdf_page
    data = await _file_of(job)
    if data is None or not await _mark(job):
        return
    try:
        upright_image, body_image = await _render(job, data)
    except pdf_render.RenderError:
        await _write(job, status="failed", error_code=ERROR_RENDER, error_message=FAILURE_REASONS[ERROR_RENDER])
        _marked = None  # 寫入成功才算拿掉
        return
    await _unmark(job.item_id, job.pdf_page)
    _marked = None
    try:
        upright, body, rotation = await _read_page(job, upright_image, body_image)
    except ocr.OcrUnavailableError:
        await sleep(BUSY_WAIT_S)  # 頁維持 pending;下一輪看 availability 決定要不要等
        return
    except ocr.OcrFailedError as exc:
        await _count_failure(job, exc.code)
        return
    _start_failures = 0
    _attempts.pop((item_id, pdf_page), None)
    await _store(job, upright, body, rotation)


async def _count_failure(job: _Job, code: str) -> None:
    global _start_failures
    if code == "start_failed":
        _start_failures += 1  # 不是這一頁的問題
        return
    key = (job.item_id, job.pdf_page)
    _attempts[key] = _attempts.get(key, 0) + 1
    if _attempts[key] >= MAX_ATTEMPTS:
        del _attempts[key]
        reason = FAILURE_REASONS.get(code, FAILURE_DEFAULT)
        await _write(job, status="failed", error_code=code, error_message=reason)


async def _store(job: _Job, upright: OcrPage, body: OcrPage, rotation: int) -> None:
    number = choose_page_number(
        upright.boxes,
        body.boxes,
        rotation,
        rotation_manual=job.manual,
        upright_height=upright.height,
        body_height=body.height,
    )
    boxes = list(body.boxes)
    if number is not None:
        boxes = remove_page_number(boxes, rotation, number[1], number[2], (upright.width, upright.height))
    await _write(
        job,
        status="done",
        text="\n".join(page_text.text_lines(boxes)),
        rotation=rotation if not job.manual else job.rotation,
        printed_page=None if number is None else number[0],
        engine=f"{body.engine}+{page_text.RULES_VERSION}"[:100],
        error_code=None,
        error_message=None,
    )


async def _write(job: _Job, **values: object) -> None:
    """只在「這一頁沒被重設或修正過、原檔沒換」時寫入;否則結果丟棄。"""
    unchanged_file = exists().where(
        PdfDocument.item_id == job.item_id, PdfDocument.file_sha256 == job.file_sha256
    )
    async with store.pages_lock(), async_session_factory() as db:
        result = await db.execute(
            update(DocPage)
            .where(
                DocPage.item_id == job.item_id,
                DocPage.pdf_page == job.pdf_page,
                DocPage.revision == job.revision,
                DocPage.edited.is_(False),
                unchanged_file,
            )
            .values(**values)
        )
        if cast("CursorResult[Any]", result).rowcount:
            await store.refresh_hash(db, job.item_id)
        await db.commit()


async def _fail_unexpected(job: _Job) -> None:
    """與 `_write` 同樣的條件:已被轉向、修正或換過原檔的頁不標失敗。"""
    global _marked
    await _write(job, status="failed", error_code="internal", error_message=FAILURE_DEFAULT)
    await _unmark(job.item_id, job.pdf_page)  # 結果被丟棄時,不把當機標記留著
    _marked = None
