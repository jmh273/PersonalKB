"""選擇視窗的生命週期(design D2):一次一個;沒有人等就關掉。不碰 FastAPI。

忙碌旗標在開執行緒之前取得,由對話框執行緒自己在 `finally` 放掉:請求被取消或斷線都不會提早放掉,
所以不可能同時有兩個視窗。所有 Win32 呼叫都不在事件迴圈上做。
"""

import asyncio
import sys
import threading
import time
from collections.abc import Awaitable, Callable

from app.services.source_picker import dialog

POLL_SECONDS = 0.1


class PickerBusyError(Exception):
    """已經有一個選擇視窗開著。"""


class PickerFailedError(Exception):
    """視窗開不了;細節只進 log。"""


def _never() -> bool:
    return False


_busy = threading.Lock()
_exit_probe: Callable[[], bool] = _never


def set_exit_probe(probe: Callable[[], bool]) -> None:
    """程式要結束了沒(`__main__.run_server` 設定);成立時關掉開著的視窗,結束流程才不會卡住。"""
    global _exit_probe
    _exit_probe = probe


def reset() -> None:
    """測試用:清掉忙碌旗標與結束探針。"""
    global _busy, _exit_probe
    _busy = threading.Lock()
    _exit_probe = _never


class _Session:
    """一次開窗:對話框執行緒與它的結果。"""

    def __init__(self, spec: dialog.DialogSpec, busy: threading.Lock) -> None:
        self.spec = spec
        self.busy = busy
        self.done = threading.Event()
        self.paths: list[str] | None = None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._work, name="source-picker", daemon=True)

    def _work(self) -> None:
        try:
            self.paths = dialog.run(self.spec)
        except BaseException as exc:  # noqa: BLE001 - 交給等待的協程
            self.error = exc
        finally:
            self.busy.release()
            self.done.set()

    def dismiss(self) -> None:
        if self.thread.native_id is not None:
            dialog.dismiss(self.thread.native_id)

    def bring_to_front(self) -> bool:
        return self.thread.native_id is not None and dialog.bring_to_front(self.thread.native_id)

    def dismiss_until_done(self) -> None:
        while not self.done.is_set():
            self.dismiss()
            time.sleep(POLL_SECONDS)


async def pick(
    kind: dialog.Kind,
    mode: dialog.Mode,
    initial: str,
    disconnected: Callable[[], Awaitable[bool]],
) -> list[str]:
    """開一個選擇視窗並等結果;取消回空清單。

    `disconnected()` 或結束探針成立時關掉視窗。沒有時間上限:使用者可以慢慢選。
    """
    busy = _busy
    if not busy.acquire(blocking=False):
        raise PickerBusyError
    session = _Session(dialog.DialogSpec(kind, mode, initial), busy)
    try:
        session.thread.start()
    except RuntimeError as exc:
        busy.release()
        print(f"[source picker] cannot start a thread: {exc}", file=sys.stderr)
        raise PickerFailedError from exc
    fronted = False
    try:
        while not session.done.is_set():
            # 重複送:視窗可能還沒建立,也可能疊著訊息框
            if _exit_probe() or await disconnected():
                await asyncio.to_thread(session.dismiss)
            elif not fronted:
                fronted = await asyncio.to_thread(session.bring_to_front)
            await asyncio.sleep(POLL_SECONDS)
    except BaseException:
        # 協程被取消或出錯:沒有人在等這個視窗了,另開執行緒把它關掉
        threading.Thread(target=session.dismiss_until_done, daemon=True).start()
        raise
    if session.error is not None:
        print(f"[source picker] {type(session.error).__name__}: {session.error}", file=sys.stderr)
        raise PickerFailedError from session.error
    return session.paths or []
