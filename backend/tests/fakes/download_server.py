"""測試用的下載伺服器(loopback):做出 design D14 列的回應。

`mode`:ok、redirect、not_found、disconnect(宣告完整長度但送一半就斷)、stall(送一半就停住)、
oversize(不宣告長度、一直送超過)、wrong_content(同長度不同內容)、slow(分塊慢慢送)。
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DownloadServer:
    def __init__(self) -> None:
        self.payload = b""
        self.mode = "ok"
        self.requests: list[str] = []
        self.release = threading.Event()  # 讓 stall 的連線在測試結束時收掉
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                owner.requests.append(self.path)
                try:
                    owner._serve(self)
                except OSError:
                    pass  # 客戶端先斷線

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/dl"

    def close(self) -> None:
        self.release.set()
        self._server.shutdown()
        self._server.server_close()

    def _head(self, handler: BaseHTTPRequestHandler, status: int, **headers: str) -> None:
        handler.send_response(status)
        for name, value in headers.items():
            handler.send_header(name.replace("_", "-"), value)
        handler.end_headers()

    def _serve(self, handler: BaseHTTPRequestHandler) -> None:
        data, mode, out = self.payload, self.mode, handler.wfile
        if mode == "not_found":
            self._head(handler, 404, Content_Length="0")
        elif mode == "redirect" and not handler.path.startswith("/moved"):
            self._head(handler, 302, Location="/moved" + handler.path, Content_Length="0")
        elif mode in ("disconnect", "stall"):
            self._head(handler, 200, Content_Length=str(len(data)))
            out.write(data[: len(data) // 2])
            out.flush()
            if mode == "stall":
                self.release.wait(20)
        elif mode == "oversize":
            self._head(handler, 200)
            for _ in range(200):
                out.write(data)
        elif mode == "slow":
            self._head(handler, 200, Content_Length=str(len(data)))
            step = max(1, len(data) // 20)
            for start in range(0, len(data), step):
                out.write(data[start : start + step])
                out.flush()
                if self.release.wait(0.05):
                    return
        else:
            body = bytes(b ^ 1 for b in data) if mode == "wrong_content" else data
            self._head(handler, 200, Content_Length=str(len(body)))
            out.write(body)
