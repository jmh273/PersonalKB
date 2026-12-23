"""單一下載安裝工作(design D9、D10):下載 → 驗證 → 解壓 → 自測 → 換位;取消;移除。

形態同 `index/jobs.py`:模組層級的單一 `asyncio.Task`,狀態只在記憶體,程式關閉等於取消,
殘留由啟動回復清掉。不碰 FastAPI,寫檔一律經 `component_files`。

🔴 `start_download` 是唯一會連外的入口,只准 `app/routers/components.py` 呼叫
(守門 `tests/unit/test_component_download_entry.py`)。
"""

import asyncio
import errno
import hashlib
import math
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.services.components import component_files, pins, status
from app.services.ocr import service
from app.services.ocr.protocol import OcrFailedError
from app.services.ocr.worker import Worker

CONNECT_TIMEOUT_S = 15.0
READ_TIMEOUT_S = 30.0  # 停住這麼久視為逾時;不設總時限
MB = 1048576

PHASE_DOWNLOADING = "downloading"
PHASE_INSTALLING = "installing"

MSG_UNREACHABLE = "連不上下載位置,請檢查網路後再試"
MSG_STALLED = "下載停住太久,請再試一次"
MSG_HTTP = "下載位置沒有回應正確的檔案,請稍後再試"
MSG_MISMATCH = "下載的檔案與預期不符,已刪除,請再試一次"
MSG_NO_SPACE = "磁碟空間不足,需要約 {mb} MB"
MSG_BUSY = "元件檔案正被其他程式使用,請稍後再試"
MSG_SELF_TEST = "元件無法在這台電腦執行"
MSG_OTHER = "安裝失敗,請再試一次"
MSG_RUNNING = "正在下載中,請等它完成或先取消"
MSG_REMOVING = "正在移除元件,請稍後再試"
MSG_INSTALLED = "已安裝,不需要下載"
MSG_COMMITTING = "正在完成安裝,無法取消"
MSG_REMOVE_WHILE_RUNNING = "下載或安裝進行中,無法移除"


class InstallRefusedError(Exception):
    """現在不受理;訊息是給使用者看的原因。"""


class NotInstalledError(Exception):
    """沒有安裝,沒有東西可移除。"""


class _Failure(Exception):
    """訊息直接給使用者看。"""


class _Cancelled(Exception):
    pass


@dataclass(frozen=True)
class JobProgress:
    phase: str
    done_bytes: int
    total_bytes: int


_task: "asyncio.Task[None] | None" = None
_progress = JobProgress(PHASE_DOWNLOADING, 0, 0)
_error: str | None = None
_cancel = threading.Event()
_committing = False
_removing = False
_self_test_worker: Worker | None = None


def reset() -> None:
    """測試用:清掉行程內狀態(上一個測試的事件迴圈已關閉,工作隨之消失)。"""
    global _task, _error, _committing, _removing, _self_test_worker
    if _self_test_worker is not None:
        _self_test_worker.kill()
    _cancel.set()
    _task = _error = _self_test_worker = None
    _committing = _removing = False


def is_running() -> bool:
    return _task is not None and not _task.done()


def job() -> JobProgress | None:
    return _progress if is_running() else None


def last_error() -> str | None:
    return _error


def refusal(current: status.ComponentStatus) -> str | None:
    """現在按「下載」/「更新」會不會被受理;不會就回原因。"""
    if _removing:
        return MSG_REMOVING
    if is_running():
        return MSG_RUNNING
    if not status.is_supported():
        return status.REASON_UNSUPPORTED
    if current.action is None:
        return current.reason or MSG_INSTALLED
    if pins.OCR_PIN is None:
        return status.REASON_NOT_OFFERED
    return None


def start_download() -> None:
    """開始下載或更新,立即返回。不受理 → InstallRefusedError。"""
    global _task, _progress, _error, _cancel
    reason = refusal(status.detect())
    if reason is not None:
        raise InstallRefusedError(reason)
    pin = pins.OCR_PIN
    assert pin is not None
    _error = None
    _cancel = threading.Event()
    _progress = JobProgress(PHASE_DOWNLOADING, 0, pin.zip_bytes)
    _task = asyncio.get_running_loop().create_task(_run(pin, _cancel))


async def wait_idle() -> None:
    """測試用:等到沒有工作。"""
    if _task is not None and not _task.done():
        await asyncio.wait([_task])
        if not _task.cancelled():
            _task.result()


async def cancel() -> None:
    """取消並等清理完成;沒有工作時不變。換位開始後不再接受。"""
    task = _task
    if task is None or task.done():
        return
    if _committing:
        raise InstallRefusedError(MSG_COMMITTING)
    _cancel.set()
    if _progress.phase == PHASE_DOWNLOADING:
        task.cancel()
    elif _self_test_worker is not None:
        _self_test_worker.kill()  # 解壓中則在項目之間看旗標
    await asyncio.wait([task])


async def remove() -> None:
    global _removing, _error
    if is_running():
        raise InstallRefusedError(MSG_REMOVE_WHILE_RUNNING)
    if _removing:
        raise InstallRefusedError(MSG_REMOVING)
    if not component_files.install_dir().exists():
        raise NotInstalledError
    _removing = True
    try:
        async with service.maintenance():
            await asyncio.to_thread(component_files.remove_installed)
    except (component_files.ComponentBusyError, OSError) as exc:
        print(f"[components] remove failed: {exc!r}", file=sys.stderr)
        raise InstallRefusedError(MSG_BUSY) from exc
    finally:
        _removing = False
    _error = None


# --- 工作本體 ---


async def _run(pin: pins.ComponentPin, cancelled: threading.Event) -> None:
    global _error, _committing
    try:
        await _install(pin, cancelled)
    except asyncio.CancelledError:
        if not cancelled.is_set():
            raise
    except (_Cancelled, component_files.ExtractCancelled):
        pass
    except Exception as exc:  # noqa: BLE001 - 背景工作的任何失敗都要變成列上的原因
        if not cancelled.is_set():
            _error = _describe(exc, pin)
            print(f"[components] install failed: {exc!r}", file=sys.stderr)
    finally:
        _committing = False
        component_files.clear_work()


def _required_bytes(pin: pins.ComponentPin) -> int:
    return pin.zip_bytes + component_files.MAX_TOTAL_BYTES


def _no_space(pin: pins.ComponentPin) -> str:
    return MSG_NO_SPACE.format(mb=math.ceil(_required_bytes(pin) / MB))


def _describe(exc: Exception, pin: pins.ComponentPin) -> str:
    if isinstance(exc, _Failure):
        return str(exc)
    if isinstance(exc, httpx.ConnectTimeout):
        return MSG_UNREACHABLE
    if isinstance(exc, httpx.TimeoutException):
        return MSG_STALLED
    if isinstance(exc, httpx.TransportError):
        return MSG_UNREACHABLE
    if isinstance(exc, httpx.HTTPError | httpx.InvalidURL):
        return MSG_HTTP
    if isinstance(exc, component_files.ComponentBusyError | PermissionError):
        return MSG_BUSY
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return _no_space(pin)
    return MSG_OTHER


def _check_cancelled(cancelled: threading.Event) -> None:
    if cancelled.is_set():
        raise _Cancelled


async def _install(pin: pins.ComponentPin, cancelled: threading.Event) -> None:
    global _progress, _committing
    if component_files.free_bytes() < _required_bytes(pin):
        raise _Failure(_no_space(pin))
    component_files.prepare_work()
    await _download(pin)
    _progress = JobProgress(PHASE_INSTALLING, pin.zip_bytes, pin.zip_bytes)
    folder = await asyncio.to_thread(
        component_files.extract, component_files.download_path(), should_cancel=cancelled.is_set
    )
    _check_cancelled(cancelled)
    _check_contents(folder, pin)
    await asyncio.to_thread(_run_self_test, folder, cancelled)
    _check_cancelled(cancelled)
    async with service.maintenance():
        _check_cancelled(cancelled)
        _committing = True
        await asyncio.to_thread(component_files.swap_in, folder)


async def _download(pin: pins.ComponentPin) -> None:
    global _progress
    timeout = httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
    digest = hashlib.sha256()
    done = 0
    with component_files.open_download() as out:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            url = pins.download_url(pin.component_version)
            async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
                if response.status_code != 200:
                    raise _Failure(MSG_HTTP)
                async for chunk in response.aiter_bytes():
                    done += len(chunk)
                    if done > pin.zip_bytes:
                        raise _Failure(MSG_MISMATCH)
                    digest.update(chunk)
                    out.write(chunk)
                    _progress = JobProgress(PHASE_DOWNLOADING, done, pin.zip_bytes)
    if done != pin.zip_bytes or digest.hexdigest() != pin.sha256:
        raise _Failure(MSG_MISMATCH)


def _check_contents(folder: Path, pin: pins.ComponentPin) -> None:
    found = status.read_descriptor(folder)
    if (
        found is None
        or found.component_version != pin.component_version
        or found.protocol not in pins.SUPPORTED_PROTOCOLS
        or not (folder / status.EXECUTABLE).is_file()
    ):
        raise _Failure(MSG_OTHER)


def _run_self_test(folder: Path, cancelled: threading.Event) -> None:
    """用正式的呼叫路徑自測:同時驗了協定與「打包版啟動打包版」。結束後子行程已關閉,資料夾可以改名。"""
    global _self_test_worker
    worker = Worker(service.command_for(folder), cwd=folder)
    _self_test_worker = worker
    try:
        _check_cancelled(cancelled)
        worker.start()
        worker.self_test()
    except OcrFailedError as exc:
        print(f"[components] self test failed: {exc}\n{worker.stderr_tail()}", file=sys.stderr)
        raise _Failure(MSG_SELF_TEST) from exc
    finally:
        worker.close()
        _self_test_worker = None
