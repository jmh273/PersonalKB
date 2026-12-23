"""一個元件子行程的生命週期(design D4、D6)。同步程式,由呼叫端放到執行緒裡跑。

非執行緒安全:一次只准一個呼叫(`service.py` 以鎖保證);`kill()` 例外,可以從別的執行緒呼叫來打斷。
任何讓對話無法繼續的情形(逾時、結束、回傳看不懂)都會結束子行程,下一次由呼叫端重新造一個。
"""

import os
import queue
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import IO

from app.services.ocr import protocol
from app.services.ocr.protocol import OcrFailedError, OcrPage, Ready

# 逾時是「不正常」的上限,不是效能目標(design D6)。
READY_TIMEOUT_S = 60.0
PAGE_TIMEOUT_S = 120.0
SELF_TEST_TIMEOUT_S = 120.0
CLOSE_TIMEOUT_S = 5.0
STDERR_KEEP_BYTES = 4096


def child_environment() -> dict[str, str]:
    """🔴 主程式本身是 PyInstaller 程式:不清掉這些,子程式會把主程式的 `_internal` 當成自己的。"""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("_PYI_", "_MEIPASS2"))
    }
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


class Worker:
    def __init__(self, command: Sequence[str], cwd: Path) -> None:
        self._command = list(command)
        self._cwd = cwd
        self._process: subprocess.Popen[bytes] | None = None
        self._lines: queue.Queue[bytes] = queue.Queue()
        self._stderr = bytearray()
        self._stderr_thread: threading.Thread | None = None
        self._ready: Ready | None = None
        self._next_id = 0

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def returncode(self) -> int | None:
        return None if self._process is None else self._process.poll()

    def stderr_tail(self) -> str:
        return bytes(self._stderr).decode("utf-8", "replace")

    def start(self) -> Ready:
        try:
            process = subprocess.Popen(
                self._command,
                cwd=self._cwd,
                env=child_environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise OcrFailedError("start_failed", str(exc)) from exc
        assert process.stdout is not None and process.stderr is not None
        self._process = process
        threading.Thread(target=self._read_stdout, args=(process.stdout,), daemon=True).start()
        self._stderr_thread = threading.Thread(
            target=self._read_stderr, args=(process.stderr,), daemon=True
        )
        self._stderr_thread.start()
        try:
            line = self._next_line(READY_TIMEOUT_S, ended="start_failed")
            self._ready = protocol.parse_ready(line)
        except OcrFailedError:
            self.kill()
            raise
        return self._ready

    def recognize(self, image: bytes) -> OcrPage:
        assert self._ready is not None, "start() first"
        message = self._request("recognize", image, PAGE_TIMEOUT_S)
        try:
            return protocol.parse_page(message, self._ready.engine)
        except OcrFailedError:
            self.kill()
            raise

    def self_test(self) -> None:
        message = self._request("self_test", None, SELF_TEST_TIMEOUT_S)
        if message.get("ok") is not True:
            self.kill()
            raise OcrFailedError("bad_reply", "self test did not report ok")

    def _request(self, op: str, image: bytes | None, timeout: float) -> dict[str, object]:
        process = self._process
        if process is None or process.poll() is not None:
            raise OcrFailedError("crashed", "the component is not running")
        self._next_id += 1
        line = protocol.encode_request(self._next_id, op, image)  # 太大在這裡丟,子行程不受影響
        assert process.stdin is not None
        # 寫入另開執行緒:子行程不讀時管道會塞滿,寫入本身也要算在逾時內(kill 之後寫入端會出錯返回)。
        threading.Thread(target=self._write, args=(process.stdin, line), daemon=True).start()
        try:
            reply = self._next_line(timeout, ended="crashed")
            return protocol.parse_reply(reply, self._next_id)
        except OcrFailedError as exc:
            if exc.code not in ("bad_image", "internal"):  # 元件自己回的錯誤:它還能繼續服務
                self.kill()
            raise

    @staticmethod
    def _write(stdin: IO[bytes], line: bytes) -> None:
        try:
            stdin.write(line)
            stdin.flush()
        except (OSError, ValueError):
            pass  # 子行程已結束:讀取端會看到 EOF 並回報

    def _next_line(self, timeout: float, *, ended: str) -> bytes:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            raise OcrFailedError("timeout", f"no answer within {timeout} s") from None
        if not line:
            raise OcrFailedError(ended, "the component exited")
        return line

    def _read_stdout(self, stream: IO[bytes]) -> None:
        try:
            while line := stream.readline(protocol.MAX_MESSAGE_BYTES):
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(b"")

    def _read_stderr(self, stream: IO[bytes]) -> None:
        """不讀走的話管道塞滿會讓元件卡死;只留最後 4 KB 供記錄。"""
        try:
            while chunk := stream.read1(65536):  # type: ignore[attr-defined]
                self._stderr += chunk
                del self._stderr[:-STDERR_KEEP_BYTES]
        except (OSError, ValueError):
            pass

    def kill(self) -> None:
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            process.kill()
        self._reap(process)

    def close(self) -> None:
        """正常關閉:關 stdin,元件讀到 EOF 就結束;時限內沒結束就 kill。"""
        process = self._process
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=CLOSE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            process.kill()
        self._reap(process)

    def _reap(self, process: "subprocess.Popen[bytes]") -> None:
        process.wait()
        if self._stderr_thread is not None:
            self._stderr_thread.join(timeout=1.0)
