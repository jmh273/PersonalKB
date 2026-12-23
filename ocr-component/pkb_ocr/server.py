"""命令列與常駐服務(design D2、D3、D4)。

🔴 模組層只用標準函式庫與本套件的輕量模組:讀取 stdin 的執行緒要在匯入重套件之前就啟動,
主程式在模型載入途中結束時,元件也要跟著走。
"""

import argparse
import os
import queue
import sys
import threading
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, BinaryIO

from pkb_ocr import netguard, protocol
from pkb_ocr.version import COMPONENT_VERSION, ENGINE_ID, PROTOCOL_VERSION

if TYPE_CHECKING:
    from pkb_ocr.engine import Engine

MAX_THREADS = 4


def default_threads() -> int:
    return min(MAX_THREADS, os.cpu_count() or 1)


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pkb-ocr")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--serve", action="store_true", help="serve requests on stdin/stdout")
    action.add_argument("--self-test", action="store_true", help="recognize the bundled image")
    action.add_argument("--version", action="store_true")
    parser.add_argument("--threads", type=_positive, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    # 管線上的預設編碼是系統碼頁:中文路徑或辨識文字會讓輸出丟例外。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parse(argv)
    if args.version:
        print(f"component {COMPONENT_VERSION}, protocol {PROTOCOL_VERSION}, engine {ENGINE_ID}")
        return 0
    threads = args.threads or default_threads()
    return serve(threads) if args.serve else self_test(threads)


def self_test(threads: int) -> int:
    netguard.install()
    try:
        from pkb_ocr import engine, selftest

        problems = selftest.run(engine.create_engine(threads))
    except Exception as exc:  # noqa: BLE001 - 任何失敗都要變成失敗碼與原因
        problems = [f"{type(exc).__name__}: {exc}"]
    if netguard.attempts:
        problems.append(f"network connection attempts: {netguard.attempts}")
    for problem in problems:
        print(f"self-test FAILED: {problem}")
    if problems:
        return 1
    print("self-test ok")
    return 0


# --- 常駐服務 ---


def _take_over_standard_streams() -> tuple[BinaryIO, BinaryIO]:
    """把協定用的管線搬到私有的 fd,標準 0/1 改指到空裝置與 stderr。

    fd 1:第三方套件(含原生碼)印到 stdout 的字不會混進協定。
    fd 0:Windows 上有執行緒卡在讀標準輸入時,某些原生 DLL 的載入查詢它會一起卡住。
    """
    requests = os.fdopen(os.dup(0), "rb")
    replies = os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return requests, replies


def _read(stream: BinaryIO, lines: "queue.Queue[bytes]") -> None:
    """讀到 EOF(主程式關閉或死掉)就立刻結束整個行程,不等手上的辨識。"""
    try:
        while line := stream.readline(protocol.MAX_MESSAGE_BYTES + 1):
            tail = line
            while len(tail) > protocol.MAX_MESSAGE_BYTES and not tail.endswith(b"\n"):
                tail = stream.readline(protocol.MAX_MESSAGE_BYTES + 1)  # 超長的行整行丟掉
                if not tail:
                    break
            lines.put(line)
    except OSError:
        pass
    os._exit(0)


def _send(replies: BinaryIO, message: bytes) -> None:
    try:
        replies.write(message)
        replies.flush()
    except OSError:  # 主程式已經不在
        os._exit(0)


def _load_engine(threads: int) -> "Engine":
    """模型在第一次辨識才載入,所以先辨識一次:就緒訊息的意思是「真的能辨識」。"""
    from pkb_ocr import engine, selftest

    loaded = engine.create_engine(threads)
    loaded.recognize(selftest.SELFTEST_IMAGE.read_bytes())
    return loaded


def serve(threads: int) -> int:
    requests, replies = _take_over_standard_streams()
    lines: queue.Queue[bytes] = queue.Queue()
    threading.Thread(target=_read, args=(requests, lines), daemon=True).start()
    netguard.install()
    try:
        engine = _load_engine(threads)
    except Exception as exc:  # noqa: BLE001 - 啟動失敗:原因進 stderr,主程式看到行程結束
        print(f"cannot start: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    _send(replies, protocol.ready_message())
    while True:
        _send(replies, _answer(engine, lines.get()))


def _answer(engine: "Engine", line: bytes) -> bytes:
    try:
        request = protocol.parse_request(line)
    except protocol.ProtocolError as exc:
        return protocol.error_message(exc.request_id, exc.code, exc.message)
    try:
        if request.image is None:
            return _self_test_reply(engine, request.id)
        return _recognize_reply(engine, request.id, request.image)
    except Exception as exc:  # noqa: BLE001 - 一張圖出錯不讓行程結束
        print(f"request {request.id} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return protocol.error_message(request.id, "internal", f"{type(exc).__name__}: {exc}")


def _self_test_reply(engine: "Engine", request_id: int) -> bytes:
    from pkb_ocr import selftest

    problems = selftest.run(engine)
    if problems:
        return protocol.error_message(request_id, "self_test_failed", "; ".join(problems))
    return protocol.result_message(request_id, ok=True)


def _recognize_reply(engine: "Engine", request_id: int, image: bytes) -> bytes:
    from pkb_ocr.engine import BadImageError

    started = time.monotonic()
    try:
        page = engine.recognize(image)
    except BadImageError as exc:
        return protocol.error_message(request_id, "bad_image", str(exc))
    return protocol.result_message(
        request_id,
        width=page.width,
        height=page.height,
        boxes=[{"points": box.points, "text": box.text, "score": box.score} for box in page.boxes],
        elapsed_ms=round((time.monotonic() - started) * 1000),
    )
