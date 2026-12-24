import argparse
import http.client
import json
import multiprocessing
import os
import socket
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable, Sequence
from typing import cast

import uvicorn

from app.config import settings
from app.listen_socket import ListenError, open_listen_sockets
from app.runtime_mode import InvalidModeError, Mode, parse_mode
from app.version import VERSION

APP_SLUG = "personalkb"
NO_BROWSER_ENV = "PKB_NO_BROWSER"
HOST = "127.0.0.1"
# 刻意避開 8000:那是本機服務最常見的預設埠,而瀏覽器的 Service Worker 與快取是綁「協定+主機+埠」的。
# 別的專案曾在同一個埠註冊過 Service Worker,就會攔截導覽、端出別人的頁面,且原專案刪掉也不會消失。
# 要低於 Windows 動態埠起點 49152,免得被臨時埠佔走。
DEFAULT_PORT = 8761
MIN_PORT = 1
MAX_PORT = 65535
# 退出碼:2 = 設定不成立而拒絕啟動;3 = 取不到監聽埠。
EXIT_NO_PORT = 3

WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", "[::]"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "[::1]", "localhost"})


def resolve_port(raw: str | None = None) -> int:
    """算出實際要監聽的埠。設錯一律回落預設,不讓 .env 打錯字變成打不開程式。"""
    if raw is None:
        raw = settings.PORT
    try:
        port = int(raw.strip())
    except (AttributeError, ValueError):
        return DEFAULT_PORT
    if not MIN_PORT <= port <= MAX_PORT:
        return DEFAULT_PORT
    return port


def resolve_host(raw: str | None = None) -> str:
    """算出實際要監聽的位址。空字串 = 127.0.0.1。"""
    if raw is None:
        raw = settings.HOST
    cleaned = (raw or "").strip()
    return cleaned or HOST


def app_url(port: int, host: str | None = None) -> str:
    """應用程式網址。一律由實際埠算出,免得監聽 A 埠卻把瀏覽器開到 B 埠。"""
    listen = resolve_host() if host is None else host
    if listen in WILDCARD_HOSTS:
        listen = HOST  # http://0.0.0.0:<port> 不是一個可以開的網址
    elif ":" in listen and not listen.startswith("["):
        listen = "[" + listen + "]"  # 裸的 IPv6 位址要加方括號才是合法網址
    return "http://" + listen + ":" + str(port)


def is_loopback_host(host: str) -> bool:
    return host in LOOPBACK_HOSTS or host.startswith("127.")


def server_responds(url: str) -> bool:
    """伺服器有沒有在回應。任何 HTTP 回應都算 —— 404 也代表它起來了。"""
    try:
        with urllib.request.urlopen(url, timeout=1):
            return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def open_browser_when_ready(
    url: str,
    *,
    probe: Callable[[str], bool] = server_responds,
    opener: Callable[[str], object] = webbrowser.open,
    sleep: Callable[[float], object] = time.sleep,
    attempts: int = 60,
    delay: float = 0.5,
) -> bool:
    """等伺服器回應了才開瀏覽器,沒等到就別開一個錯誤頁給使用者看。"""
    for attempt in range(attempts):
        if probe(url):
            opener(url)
            return True
        if attempt < attempts - 1:
            sleep(delay)
    print("The server is not ready yet; open " + url + " yourself in a moment.")
    return False


def schedule_browser_open(port: int) -> bool:
    """在背景等待並開啟瀏覽器。CI 與自動化用環境變數關掉(執行機的主控台沒有人)。"""
    if os.environ.get(NO_BROWSER_ENV):
        return False
    threading.Thread(target=open_browser_when_ready, args=(app_url(port),), daemon=True).start()
    return True


def identify_occupant(url: str) -> str:
    """占著埠的是誰:`ours`(本程式)、`other`(別的程式)、`silent`(沒有回應,可能還在啟動)。"""
    # 不走系統或環境的 Proxy:問的是本機的埠。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(fullurl=url + "/api/v1/mode", timeout=1) as response:  # 關鍵字:不是開檔
            data = json.loads(response.read(65536))
    except urllib.error.HTTPError:
        return "other"
    except OSError:  # 要在 HTTPException 之前:RemoteDisconnected 兩者都是
        return "silent"
    except (ValueError, http.client.HTTPException):
        return "other"
    return "ours" if isinstance(data, dict) and {"mode", "version"} <= data.keys() else "other"


def report_bind_failure(
    mode: Mode,
    host: str,
    port: int,
    error: ListenError,
    *,
    probe: Callable[[str], str] | None = None,
    opener: Callable[[str], object] | None = None,
    sleep: Callable[[float], object] = time.sleep,
    attempts: int = 60,
    delay: float = 0.5,
) -> int:
    """取不到埠:說明原因;桌面模式下若占用者是本程式,開啟既有的畫面(使用者再按兩下 exe 的情形)。

    在主執行緒做完才返回:背景執行緒會隨行程一起消失。訊息一律英文 ASCII。
    """
    probe = probe or identify_occupant
    opener = opener or webbrowser.open
    print(f"Cannot listen on port {port}: {error}")
    if mode is Mode.SERVER or os.environ.get(NO_BROWSER_ENV) or not error.in_use:
        print("Close the program that is using the port, or set PKB_PORT to another port.")
        return EXIT_NO_PORT
    url = app_url(port, host)
    print("Checking whether this app is already running...")
    for attempt in range(attempts):
        occupant = probe(url)
        if occupant == "ours":
            print("The app is already running; opening " + url)
            opener(url)
            return EXIT_NO_PORT
        if occupant == "other":
            print(f"Port {port} is used by another program; set PKB_PORT to another port.")
            return EXIT_NO_PORT
        if attempt < attempts - 1:
            sleep(delay)
    print(f"Port {port} is in use and nothing answers on it; try again later or set PKB_PORT.")
    return EXIT_NO_PORT


def run_server(sockets: list[socket.socket], host: str, port: int) -> int:
    """在已經綁好的 socket 上執行伺服器(`uvicorn.run` 沒有 `sockets` 參數);補上它原本做的事。"""
    from app.services.source_picker import service as source_picker

    server = uvicorn.Server(uvicorn.Config("app.main:app", host=host, port=port))
    # uvicorn 先等進行中的請求做完才跑收尾:等使用者選檔的那個請求要靠這支探針自己關掉視窗。
    source_picker.set_exit_probe(lambda: server.should_exit)
    # 給 `sockets` 時 uvicorn 不印「running on」那一行。
    print(f"Starting on {app_url(port, host)} (press CTRL+C to quit)", flush=True)
    try:
        server.run(sockets=sockets)
    except KeyboardInterrupt:
        pass
    return 0 if server.started else 1


def upgrade_database_if_present() -> None:
    # 🔴 這一步 MUST 在 serve() 裡、run_server 之前:打包版沒有 alembic 命令列,不會有人替你跑。
    # 冒煙腳本的「建立再讀回」專門抓這一步被跳過的 bundle。
    from app.db_migrations import upgrade_database

    upgrade_database()


def recover_knowledge_base() -> None:
    """完成上次程式中途結束留下的知識庫作業(往回滾或往前清理)。失敗只印到 stderr,不中斷啟動。"""
    import sys

    from app.services.library import kb_files

    try:
        problems = kb_files.recover()
    except Exception as exc:  # noqa: BLE001 - 啟動回復不因任何錯誤而擋住啟動
        print(f"[kb recover] failed: {exc}", file=sys.stderr)
        return
    for problem in problems:
        print(f"[kb recover] {problem}", file=sys.stderr)


def load_kb_dir_override() -> None:
    """把設定頁存的知識庫位置載入行程內覆寫值(design D12);失敗只印到 stderr,不中斷啟動。"""
    import sys

    from app.services import settings as settings_service

    try:
        settings_service.load_kb_dir_override()
    except Exception as exc:  # noqa: BLE001 - 讀不到就用環境設定或預設位置
        print(f"[kb dir] failed to load the saved location: {exc}", file=sys.stderr)


def recover_vector_store() -> None:
    """完成上次程式在換名途中結束留下的向量資料夾(design D5);失敗只印到 stderr,不中斷啟動。"""
    import sys

    from app.services.index import vector_store

    try:
        problems = vector_store.recover()
    except Exception as exc:  # noqa: BLE001 - 向量檔可以重算,不因回復失敗而擋住啟動
        print(f"[index recover] failed: {exc}", file=sys.stderr)
        return
    for problem in problems:
        print(f"[index recover] {problem}", file=sys.stderr)


def recover_components() -> None:
    """清掉上次下載或安裝留下的暫存、換位途中中斷時移回舊元件(design D7);失敗只印到 stderr,不中斷啟動。"""
    import sys

    from app.services.components import component_files

    try:
        problems = component_files.recover()
    except Exception as exc:  # noqa: BLE001 - 元件是選用的,不因回復失敗而擋住啟動
        print(f"[components recover] failed: {exc}", file=sys.stderr)
        return
    for problem in problems:
        print(f"[components recover] {problem}", file=sys.stderr)


def take_startup_snapshot() -> None:
    """server 模式:在資料庫升級**之前**留一份快照(同時是每次更新前的備份)。

    第一次安裝時資料庫檔還不存在,沒有東西可快照,不算錯誤。失敗只記錄、不中斷啟動。
    """
    from datetime import datetime

    from app.db_snapshots import SNAPSHOT_DIR_NAME, snapshot_safely, snapshot_source_path
    from app.version import runtime_path

    db_path = snapshot_source_path(settings.DATABASE_URL)
    if db_path is None or not db_path.exists():
        return
    snapshot_safely(db_path, runtime_path(SNAPSHOT_DIR_NAME), "startup", datetime.now())


def check_mode_prerequisites(mode: Mode) -> list[str]:
    """各模式啟動前必須成立的條件;回傳不成立項目的訊息(空 = 通過)。"""
    if mode is Mode.SERVER:
        from app.startup_checks import check_database_location, check_server_data_dir

        problems = check_server_data_dir(os.environ)
        if not problems:
            problems = check_database_location(settings.DATABASE_URL, os.environ)
        return problems
    return []


def serve() -> int:
    """解析執行模式、做啟動前檢查、取得監聽埠,然後啟動伺服器。

    退出碼 2 = 設定不成立而拒絕啟動;3 = 取不到監聽埠。
    """
    # 🔴 無法辨識的模式拒絕啟動,不回落任何一個模式。
    try:
        mode = parse_mode(settings.MODE)
    except InvalidModeError as exc:
        print(str(exc))
        return 2

    problems = check_mode_prerequisites(mode)
    if problems:
        for problem in problems:
            print("[startup check] " + problem)
        return 2

    host = resolve_host()
    if not is_loopback_host(host):
        print("Warning: this app has no login; anyone who can reach " + host + " can read and write your data.")

    port = resolve_port()
    # 🔴 MUST 先取得埠再動任何資料(design D16):第二份程式不可清掉第一份正在用的暫存或搶著升級資料庫。
    try:
        sockets = open_listen_sockets(host, port)
    except ListenError as exc:
        return report_bind_failure(mode, host, port, exc)
    try:
        if mode is Mode.SERVER:
            take_startup_snapshot()
        upgrade_database_if_present()
        load_kb_dir_override()
        recover_knowledge_base()
        recover_vector_store()
        recover_components()
        # server 模式一律不開瀏覽器:伺服器上沒有人在看螢幕。
        if mode is not Mode.SERVER:
            schedule_browser_open(port)
        return run_server(sockets, host, port)
    finally:
        for sock in sockets:
            sock.close()


def _check_numpy() -> str:
    from app.services.index import vector_store

    vector_store.float16_roundtrip_check()
    return "numpy float16 round trip ok"


def _check_dpapi() -> str:
    from app.llm import secrets

    probe = "self-test-key-0123456789"
    if secrets.unprotect_key(secrets.protect_key(probe)) != probe:
        raise AssertionError("DPAPI round trip returned a different value")
    return "DPAPI round trip ok"


def _check_sdk() -> str:
    from app.llm.transport import sdk_version

    return "google-genai " + sdk_version() + " loaded"


def _check_pdf() -> str:
    from app.services.documents.extract_pdf import extract_pdf
    from app.services.documents.selftest_pdf import SELFTEST_PDF, SELFTEST_TEXT

    text = "".join("".join(line.text.split()) for line in extract_pdf(SELFTEST_PDF).lines)
    if text != SELFTEST_TEXT:
        raise AssertionError(f"extracted {text!r}, expected {SELFTEST_TEXT!r}")
    return "PDF extraction ok"


def _check_pdf_render() -> str:
    """打包版少了 pdfium.dll 或 Pillow 的原生模組時紅在這裡(匯入寫在函式內,失敗才歸到這一步)。"""
    import asyncio

    from PIL import ImageFile

    from app.services.documents import pdf_render
    from app.services.documents.selftest_render import RENDER_CHECK_PDF

    page = asyncio.run(pdf_render.render_page(RENDER_CHECK_PDF, 1, pdf_render.VIEW_DPI))
    # 編成 JPEG 再解回來:打包版的 Pillow JPEG 編碼與解碼外掛都要走到
    parser = ImageFile.Parser()
    parser.feed(pdf_render.encode_jpeg(page))
    picture = parser.close()
    # 144 x 144 pt 在 130 DPI;黑色正方形在左上,其他三個象限是白的
    if picture.size != (260, 260):
        raise AssertionError(f"unexpected size {picture.size}")
    gray = picture.convert("L")
    for point, black in (((65, 65), True), ((195, 65), False), ((65, 195), False), ((195, 195), False)):
        # 灰階圖的像素是整數;套件的型別是多種模式的聯集。JPEG 有少量失真,留餘裕
        level = cast(int, gray.getpixel(point))
        if (level > 40) if black else (level < 215):
            raise AssertionError(f"pixel {point} has gray level {level}")
    return "PDF render ok"


def _check_docx() -> str:
    import io

    from docx import Document

    from app.services.documents.extract_docx import extract_docx

    document = Document()  # 讀套件內的 templates/default.docx:打包時漏收資料檔會在這裡失敗
    document.add_heading("自測", 1)
    table = document.add_table(rows=2, cols=2)
    for row, cells in enumerate((("a", "b"), ("c", "d"))):
        for column, text in enumerate(cells):
            table.cell(row, column).text = text
    buffer = io.BytesIO()
    document.save(buffer)
    lines = [line.text for line in extract_docx(buffer.getvalue()).lines]
    if lines != ["自測", "a | b", "c | d"]:
        raise AssertionError(f"read back {lines!r}")
    return "docx round trip ok"


def _check_source_picker() -> str:
    """打包版少了 ctypes 或系統的對話框元件開不起來時紅在這裡;只建立與設定物件,不開視窗。"""
    from app.services.source_picker import dialog

    dialog.check()
    return "source picker ok"


def self_test() -> int:
    """打包版自測:在建好的執行檔上跑,抓「原始碼模式與單元測試看不見」的原生庫缺陷。

    ① numpy float16 向量存取來回 ② Windows DPAPI 加解密來回 ③ Gemini SDK 可載入
    ④ 內建中文 PDF 抽字(pdfminer,需要 CMap 資料檔)、無字型的自製 PDF 算繪一頁、比對像素(pdfium 與 Pillow 的原生庫) ⑤ python-docx 寫入再讀回(證明 lxml 與範本 default.docx 在凍結後都在)
    ⑥ 建立並設定 Windows 的選擇視窗物件(不開視窗)。
    不需要網路、不碰資料庫與知識庫。全過印 `self-test ok`、退出 0;任一失敗印原因、退出 1。
    """
    steps = (
        ("numpy", _check_numpy),
        ("DPAPI", _check_dpapi),
        ("google-genai", _check_sdk),
        ("PDF", _check_pdf),
        ("PDF render", _check_pdf_render),
        ("docx", _check_docx),
        ("source picker", _check_source_picker),
    )
    for name, step in steps:
        try:
            print(step())
        except Exception as exc:  # noqa: BLE001 - 任何失敗都要指名是哪一步
            print(f"self-test FAILED at {name}: {type(exc).__name__}: {exc}")
            return 1
    print("self-test ok")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    # 🔴 打包版的健康檢查旗標:CI 在建好的執行檔上跑它,輸出「<slug> <版號>」。
    # 為每個「靜態分析看不見的相依」(字串 import、原生庫、執行期才決定的模組名)再加一個類似的
    # 自測旗標,在建好的執行檔上跑 —— 原始碼模式與單元測試永遠看不見那一類缺陷。
    parser.add_argument("--health-check", action="store_true")
    # 打包版自測旗標(numpy、DPAPI、Gemini SDK、PDF 抽字與算繪、docx、選擇視窗;design D16、D13):app.spec 要求「加了有原生庫的套件時加一個」。
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.health_check:
        from app.main import app

        assert app is not None
        print(APP_SLUG, VERSION)
        return 0

    if args.self_test:
        return self_test()

    return serve()


if __name__ == "__main__":
    # 🔴 MUST 是這個區塊的第一個敘述。凍結後的子行程(multiprocessing)是「再執行一次這支 exe」;
    # 少了這一行,子行程會跑進 main(),行程池當場 BrokenProcessPool —— 而原始碼模式完全正常。
    # 守門:tests/unit/test_entrypoint.py;打包版實證要在建好的執行檔上跑。
    multiprocessing.freeze_support()
    raise SystemExit(main())
