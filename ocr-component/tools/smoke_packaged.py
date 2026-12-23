"""對 zip 解開後的 `pkb-ocr.exe` 冒煙(design D13、D14)。只用標準函式庫。

  python tools/smoke_packaged.py --zip dist/pkb-ocr-v1-windows-x64.zip
解到含中文與空白的暫存路徑、清空 PATH、工作目錄設在別處。

退出碼(訊息開頭的標籤指出是哪一段):
  0 通過;2 用法錯誤;10 [SMOKE-CONTENTS];11 [SMOKE-SELFTEST];12 [SMOKE-PROTOCOL];13 [SMOKE-SHUTDOWN]
"""

import argparse
import base64
import importlib.util
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

SOURCE = Path(__file__).resolve().parents[1] / "pkb_ocr"
READY_TIMEOUT_S = 60
PAGE_TIMEOUT_S = 120
SHUTDOWN_TIMEOUT_S = 5
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

REQUIRED = (
    "ocr/pkb-ocr.exe",
    "ocr/component.json",
    # 乾淨的 Windows 可能沒有 VC++ 執行階段,要隨附。
    "ocr/_internal/vcruntime140.dll",
    "ocr/_internal/vcruntime140_1.dll",
    "ocr/_internal/msvcp140.dll",
    "ocr/licenses/python/license.txt",
    "ocr/licenses/rapidocr/license",
    "ocr/licenses/rapidocr/model_licenses.md",
)
LICENSED_PACKAGES = (
    "numpy",
    "omegaconf",
    "onnxruntime",
    "opencv-python-headless",
    "pillow",
    "pyclipper",
    "shapely",
)
TEST_TOOLS = frozenset({"pytest", "_pytest", "mypy", "ruff", "pyinstaller"})


class SmokeFailure(Exception):
    def __init__(self, code: int, tag: str, message: str) -> None:
        super().__init__(f"[{tag}] {message}")
        self.code = code


def contents(message: str) -> SmokeFailure:
    return SmokeFailure(10, "SMOKE-CONTENTS", message)


def check_contents(archive: zipfile.ZipFile) -> None:
    names = [name for name in archive.namelist() if not name.endswith("/")]
    outside = [n for n in names if not n.startswith("ocr/") or ".." in PurePosixPath(n).parts]
    if outside:
        raise contents(f"entries outside ocr/: {outside[:5]}")
    lowered = {name.lower() for name in names}
    problems = [f"missing {name}" for name in REQUIRED if name not in lowered]
    for package in LICENSED_PACKAGES:
        if not any(name.startswith(f"ocr/licenses/{package}/") for name in lowered):
            problems.append(f"missing the license of {package}")
    for name in names:
        parts = PurePosixPath(name.lower()).parts
        if parts[-1].startswith("opencv_videoio_ffmpeg"):
            problems.append(f"video codec library: {name}")
        elif "cls" in parts[-1] and parts[-1].endswith(".onnx"):
            problems.append(f"unused model: {name}")
        elif parts[1] == "_internal" and TEST_TOOLS.intersection(parts[2:-1]):
            problems.append(f"development tool: {name}")
    if problems:
        raise contents("; ".join(problems[:10]))
    check_descriptor(json.loads(archive.read("ocr/component.json").decode("utf-8")))


def check_descriptor(data: Any) -> None:
    if not (
        isinstance(data, dict)
        and data.get("name") == "ocr"
        and type(data.get("component_version")) is int
        and type(data.get("protocol")) is int
        and isinstance(data.get("engine"), str)
    ):
        raise contents(f"component.json is wrong: {data!r}")


def clean_environment() -> dict[str, str]:
    keep = {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP"}
    env = {key: value for key, value in os.environ.items() if key.upper() in keep}
    env["PATH"] = ""
    return env


def check_self_test(exe: Path, cwd: Path) -> None:
    done = subprocess.run(
        [str(exe), "--self-test"],
        cwd=cwd,
        env=clean_environment(),
        capture_output=True,
        timeout=PAGE_TIMEOUT_S,
        creationflags=NO_WINDOW,
        check=False,
    )
    output = (done.stdout + done.stderr).decode("utf-8", "replace").strip()
    if done.returncode != 0 or "self-test ok" not in output:
        raise SmokeFailure(11, "SMOKE-SELFTEST", f"exit code {done.returncode}\n{output}")
    print("self-test ok")


def expected_lines() -> list[str]:
    spec = importlib.util.spec_from_file_location("selftest_file", SOURCE / "selftest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.EXPECTED_LINES)


def read_message(lines: "queue.Queue[bytes]", timeout: float) -> Any:
    try:
        line = lines.get(timeout=timeout)
        return json.loads(line.decode("utf-8"))
    except (queue.Empty, ValueError) as exc:
        raise SmokeFailure(12, "SMOKE-PROTOCOL", f"no readable answer: {exc!r}") from exc


def converse(process: "subprocess.Popen[bytes]") -> None:
    assert process.stdin is not None and process.stdout is not None
    lines: queue.Queue[bytes] = queue.Queue()
    stdout = process.stdout

    def pump() -> None:
        for line in iter(stdout.readline, b""):
            lines.put(line)

    threading.Thread(target=pump, daemon=True).start()
    ready = read_message(lines, READY_TIMEOUT_S)
    if ready.get("type") != "ready" or ready.get("protocol") != 1:
        raise SmokeFailure(12, "SMOKE-PROTOCOL", f"not a ready message: {ready!r}")
    image = base64.b64encode((SOURCE / "assets" / "selftest.png").read_bytes()).decode("ascii")
    request = {"protocol": 1, "id": 1, "op": "recognize", "image": image}
    process.stdin.write(json.dumps(request).encode("utf-8") + b"\n")
    process.stdin.flush()
    reply = read_message(lines, PAGE_TIMEOUT_S)
    found = [box["text"].replace(" ", "") for box in reply.get("boxes", [])]
    if reply.get("id") != 1 or found != expected_lines():
        raise SmokeFailure(12, "SMOKE-PROTOCOL", f"unexpected result: {reply!r}"[:500])
    print(f"protocol ok: {len(found)} lines recognized")


def check_protocol_and_shutdown(exe: Path, cwd: Path) -> None:
    process = subprocess.Popen(
        [str(exe), "--serve"],
        cwd=cwd,
        env=clean_environment(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )
    try:
        converse(process)
        assert process.stdin is not None
        process.stdin.close()
        try:
            code = process.wait(SHUTDOWN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise SmokeFailure(
                13, "SMOKE-SHUTDOWN", "still running 5 s after stdin closed"
            ) from None
        if code != 0:
            raise SmokeFailure(13, "SMOKE-SHUTDOWN", f"exit code {code}")
        print("shutdown ok")
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()


def smoke(zip_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="pkb ocr 冒煙 ", ignore_cleanup_errors=True) as temp:
        install = Path(temp) / "安裝 位置"
        elsewhere = Path(temp) / "別處"
        elsewhere.mkdir()
        with zipfile.ZipFile(zip_path) as archive:
            check_contents(archive)
            print(f"contents ok: {len(archive.namelist())} entries")
            archive.extractall(install)
        exe = install / "ocr" / "pkb-ocr.exe"
        check_self_test(exe, elsewhere)
        check_protocol_and_shutdown(exe, elsewhere)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True, type=Path)
    args = parser.parse_args()
    if not args.zip.is_file():
        print(f"zip not found: {args.zip}", file=sys.stderr)
        return 2
    try:
        smoke(args.zip)
    except SmokeFailure as failure:
        print(failure, file=sys.stderr)
        return failure.code
    print("smoke ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
