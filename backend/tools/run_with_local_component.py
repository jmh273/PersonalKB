"""開發用:以本機建好的元件 zip 走完下載、安裝、辨識就緒、移除(design D8)。

在行程內把釘選值換成這個 zip、在 loopback 起一台只給這個檔的伺服器,然後照常啟動主程式。
正式版沒有任何執行期開關能改下載位置;本檔在 `tools/`,不會進打包版,凍結環境下也拒絕執行。

用法(在 backend/;建議用丟棄式資料目錄):
  uv run python -m tools.run_with_local_component --zip ..\\ocr-component\\dist\\pkb-ocr-v1-windows-x64.zip
環境變數:`PKB_DATA_DIR`(資料目錄)、`PKB_PORT`(埠)、`PKB_NO_BROWSER=1`(不開瀏覽器)。
"""

import argparse
import hashlib
import importlib.util
import json
import shutil
import sys
import threading
import zipfile
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.services.components import pins

BACKEND = Path(__file__).resolve().parents[1]


def read_pin(zip_path: Path) -> pins.ComponentPin:
    with zipfile.ZipFile(zip_path) as archive:
        descriptor = json.loads(archive.read("ocr/component.json").decode("utf-8"))
    with open(zip_path, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return pins.ComponentPin(descriptor["component_version"], digest, zip_path.stat().st_size)


def serve_file(zip_path: Path, pin: pins.ComponentPin) -> ThreadingHTTPServer:
    """只回應這一個檔的下載路徑,其他一律 404。"""
    expected = (
        f"/{pins.release_tag(pin.component_version)}/{pins.asset_name(pin.component_version)}"
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != expected:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(pin.zip_bytes))
            self.end_headers()
            try:
                with open(zip_path, "rb") as handle:
                    shutil.copyfileobj(handle, self.wfile)
            except ConnectionError:
                pass  # 使用者按了取消

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def use_local_component(zip_path: Path) -> ThreadingHTTPServer:
    """換掉行程內的釘選值,回傳提供下載的伺服器。"""
    pin = read_pin(zip_path)
    server = serve_file(zip_path, pin)
    pins.DOWNLOAD_BASE = f"http://127.0.0.1:{server.server_address[1]}"
    pins.OCR_PIN = pin
    return server


def _application_serve() -> Callable[[], int]:
    """載入 `backend/__main__.py`(以 `-m` 執行時,`__main__` 這個名字是本工具自己)。"""
    spec = importlib.util.spec_from_file_location("application_entry", BACKEND / "__main__.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    serve: Callable[[], int] = module.serve
    return serve


def main(argv: Sequence[str] | None = None) -> int:
    if getattr(sys, "frozen", False):
        print("This tool is for development only; it does not run in a packaged build.")
        return 2
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True, type=Path)
    args = parser.parse_args(argv)
    if not args.zip.is_file():
        print(f"zip not found: {args.zip}")
        return 2
    server = use_local_component(args.zip.resolve())
    print(f"Serving {args.zip.name} at {pins.DOWNLOAD_BASE} (this process only)")
    try:
        return _application_serve()()
    finally:
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
