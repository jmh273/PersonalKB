"""假的 OCR 元件:照協定說話的 Python 腳本,做出 design D14 列的各種壞行為。

用法:`python fake_component.py <行為> [--log 檔] [--delay 秒] [--marker 檔]`。
`--log` 每次啟動附加一行自己的 PID(測試靠它數啟動次數、確認沒有殘留行程);
ready 訊息的 `engine` 放一段 JSON(pid、cwd、環境變數),讓測試看到子行程實際拿到什麼。
只用標準函式庫:它跑在獨立行程,不匯入 app。
"""

import argparse
import json
import os
import sys
import time

# 安全網:任何「賴著不走」的行為最多撐這麼久,測試中途被打斷也不會永遠留下行程。
MAX_LIFETIME_S = 30.0


def send(message: dict[str, object]) -> None:
    sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def linger() -> None:
    time.sleep(MAX_LIFETIME_S)
    os._exit(9)


def noise() -> None:
    sys.stderr.buffer.write(b"x" * (1024 * 1024) + b"\nlast-stderr-line\n")
    sys.stderr.buffer.flush()


def ready(behavior: str) -> None:
    env = {k: v for k, v in os.environ.items() if k.startswith(("_PYI_", "_MEIPASS", "PYINSTALLER_"))}
    engine = json.dumps({"pid": os.getpid(), "cwd": os.getcwd(), "env": env})
    protocol = 2 if behavior == "wrong_protocol" else 1
    send({"protocol": protocol, "type": "ready", "component_version": 1, "engine": engine})


def reply(behavior: str, request: dict[str, object], args: argparse.Namespace) -> None:
    head: dict[str, object] = {"protocol": 1, "id": request["id"]}
    if behavior == "crash" or (behavior == "crash_once" and not os.path.exists(args.marker)):
        if args.marker:
            with open(args.marker, "w") as handle:
                handle.write("crashed")
        print("about to crash", file=sys.stderr, flush=True)
        os._exit(3)
    if behavior == "hang":
        linger()
    if behavior == "not_json":
        sys.stdout.buffer.write(b"Traceback (most recent call last):\n")
        sys.stdout.buffer.flush()
        return
    if behavior == "wrong_id":
        head["id"] = 999999
    if behavior == "wrong_shape":
        send({**head, "type": "result", "width": "wide"})
        return
    if behavior in ("bad_image", "internal_error"):
        code = "bad_image" if behavior == "bad_image" else "internal"
        send({**head, "type": "error", "code": code, "message": "boom"})
        return
    time.sleep(args.delay)
    if request["op"] == "self_test":
        if behavior == "fail_self_test":
            send({**head, "type": "error", "code": "self_test_failed", "message": "missing line"})
        else:
            send({**head, "type": "result", "ok": True})
        return
    box = {"points": [[0, 0], [10, 0], [10, 5], [0, 5]], "text": f"中文 {request['image']}", "score": 0.5}
    send({**head, "type": "result", "width": 100, "height": 50, "boxes": [box], "elapsed_ms": 1})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("behavior")
    parser.add_argument("--log", default="")
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--marker", default="")
    args = parser.parse_args()
    behavior = args.behavior
    if args.log:
        with open(args.log, "a") as handle:
            handle.write(f"{os.getpid()}\n")
    if behavior == "exit_at_start":
        print("cannot load model", file=sys.stderr, flush=True)
        sys.exit(1)
    if behavior == "never_ready":
        linger()
    if behavior == "noisy_stderr":
        noise()
    ready(behavior)
    if behavior == "not_reading":
        linger()
    for line in iter(sys.stdin.buffer.readline, b""):
        if behavior == "noisy_stderr":
            noise()
        reply(behavior, json.loads(line), args)
    if behavior == "ignore_eof":
        linger()


if __name__ == "__main__":
    main()
