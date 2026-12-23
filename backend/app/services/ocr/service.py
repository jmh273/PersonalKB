"""給主程式其他部分用的介面(design D5、D6、D10):元件能不能用、辨識一張圖。不碰 FastAPI。

本版只開一個子行程,依序處理。以 `threading.Lock` 保證一次一張(不綁事件迴圈);
閒置 `IDLE_SECONDS` 後關閉子行程釋放記憶體。移除與更新前用 `maintenance()` 讓出元件資料夾。
"""

import asyncio
import sys
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from app.services.components import component_files, status
from app.services.ocr.protocol import OcrFailedError, OcrPage
from app.services.ocr.worker import Worker

__all__ = [
    "Availability",
    "OcrFailedError",
    "OcrPage",
    "OcrUnavailableError",
    "availability",
    "maintenance",
    "recognize",
]

IDLE_SECONDS = 60.0
REASON_MAINTENANCE = "元件暫時不可用"


class OcrUnavailableError(Exception):
    """現在沒有元件可用;`code`:not_installed、incompatible、broken、unsupported、maintenance。"""

    def __init__(self, code: str, reason: str | None = None) -> None:
        super().__init__(f"{code}: {reason}" if reason else code)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class Availability:
    available: bool
    code: str | None = None
    reason: str | None = None


_lock = threading.Lock()  # 持有者才能碰 _worker
_worker: Worker | None = None
_idle_timer: threading.Timer | None = None
_maintenance = 0


def command_for(folder: Path) -> list[str]:
    return [str(folder / status.EXECUTABLE), "--serve"]


def availability() -> Availability:
    if _maintenance:
        return Availability(False, "maintenance", REASON_MAINTENANCE)
    current = status.detect()
    if current.state == "installed":
        return Availability(True)
    return Availability(False, current.state, current.reason)


def is_busy() -> bool:
    return _lock.locked()


async def recognize(image: bytes) -> OcrPage:
    return await asyncio.to_thread(_recognize, image)


def _recognize(image: bytes) -> OcrPage:
    if _maintenance:  # 進鎖之前就拒絕:維護期間不讓呼叫端排隊等
        raise OcrUnavailableError("maintenance", REASON_MAINTENANCE)
    with _lock:
        found = availability()  # 排隊期間進了維護也在這裡擋下:不搶在移除或更新之前
        if not found.available:
            assert found.code is not None
            raise OcrUnavailableError(found.code, found.reason)
        _cancel_idle_timer()
        try:
            return _running_worker().recognize(image)
        finally:
            if _worker is not None and not _worker.alive:
                _log_stderr(_worker)
                _close_worker()
            elif _worker is not None:
                _arm_idle_timer()


def _running_worker() -> Worker:
    global _worker
    if _worker is not None and _worker.alive:
        return _worker
    _close_worker()
    folder = component_files.install_dir()
    fresh = Worker(command_for(folder), cwd=folder)
    try:
        fresh.start()
    except OcrFailedError:
        _log_stderr(fresh)
        raise
    _worker = fresh
    return fresh


def _log_stderr(worker: Worker) -> None:
    print(f"[ocr] component failed; stderr tail:\n{worker.stderr_tail()}", file=sys.stderr)


def _close_worker() -> None:
    global _worker
    if _worker is not None:
        _worker.close()
        _worker = None


def _cancel_idle_timer() -> None:
    global _idle_timer
    if _idle_timer is not None:
        _idle_timer.cancel()
        _idle_timer = None


def _arm_idle_timer() -> None:
    global _idle_timer
    _idle_timer = threading.Timer(IDLE_SECONDS, _close_if_idle)
    _idle_timer.daemon = True
    _idle_timer.start()


def _close_if_idle() -> None:
    if not _lock.acquire(blocking=False):
        return  # 正在辨識:做完會重新計時
    try:
        if _idle_timer is threading.current_thread():  # 已被取消或換新的計時器不算
            _close_worker()
    finally:
        _lock.release()


@asynccontextmanager
async def maintenance() -> AsyncIterator[None]:
    """擋下新的辨識、等目前這張做完、關閉子行程;區塊內元件資料夾沒有人在用。"""
    global _maintenance
    _maintenance += 1
    try:
        while not _lock.acquire(blocking=False):  # 輪詢:被取消時不會留下已上鎖的執行緒
            await asyncio.sleep(0.05)
        try:
            _cancel_idle_timer()
            await asyncio.to_thread(_close_worker)
            yield
        finally:
            _lock.release()
    finally:
        _maintenance -= 1


def reset() -> None:
    """測試用:結束子行程、清掉行程內狀態。"""
    global _lock, _worker, _maintenance
    _cancel_idle_timer()
    if _worker is not None:
        _worker.kill()
        _worker = None
    _maintenance = 0
    _lock = threading.Lock()
