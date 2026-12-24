"""進入點(__main__.py)的守門。

進入點的檔名是 __main__,不能以一般方式 import,所以用檔案路徑載入。
這幾條守的是「打包版專屬」的失敗形態:開發模式與其他單元測試完全正常、只有建好的執行檔壞掉。
"""

import ast
import importlib.util
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

import pytest

from app.config import settings
from app.startup_checks import NOT_A_MOUNT_MARKER
from app.version import DATA_DIR_ENV, VERSION

if TYPE_CHECKING:
    from PIL import Image

ENTRYPOINT = Path(__file__).resolve().parents[2] / "__main__.py"


def _load_entrypoint() -> ModuleType:
    spec = importlib.util.spec_from_file_location("entrypoint_under_test", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_server(
    entry: ModuleType, monkeypatch: pytest.MonkeyPatch, on_run: Callable[[], object], on_bind: Callable[[], object] = lambda: None
) -> None:
    """替換綁定與伺服器:單元測試不碰真的埠(使用者可能正開著程式,`-n` 平行時也會互撞)。"""

    def bind(host: str, port: int) -> list[object]:
        on_bind()
        return []

    def run(sockets: list[object], host: str, port: int) -> int:
        on_run()
        return 0

    monkeypatch.setattr(entry, "open_listen_sockets", bind)
    monkeypatch.setattr(entry, "run_server", run)


def test_freeze_support_is_the_first_statement_of_the_main_block() -> None:
    tree = ast.parse(ENTRYPOINT.read_text(encoding="utf-8"))
    main_blocks = [
        node
        for node in tree.body
        if isinstance(node, ast.If) and "__main__" in ast.dump(node.test)
    ]
    assert main_blocks, "no `if __name__ == '__main__':` block"
    first = main_blocks[0].body[0]
    assert isinstance(first, ast.Expr) and isinstance(first.value, ast.Call)
    assert ast.unparse(first.value.func) == "multiprocessing.freeze_support"


def test_health_check_prints_slug_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _load_entrypoint()
    assert entry.main(["--health-check"]) == 0
    assert capsys.readouterr().out.split() == [entry.APP_SLUG, VERSION]


def test_serve_upgrades_the_database_before_starting_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    # 打包版沒有 alembic 命令列:migration MUST 由 serve() 自己跑,而且在 uvicorn.run 之前。
    entry = _load_entrypoint()
    calls: list[str] = []
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: calls.append("upgrade"))
    _fake_server(entry, monkeypatch, lambda: calls.append("run"), lambda: calls.append("bind"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert calls == ["bind", "upgrade", "run"]


def test_serve_recovers_the_knowledge_base_between_upgrade_and_start(monkeypatch: pytest.MonkeyPatch) -> None:
    # 上次中途結束的搬檔作業要在伺服器開始接請求之前完成回復,而且在資料庫升級之後。
    from app.services.library import kb_files

    entry = _load_entrypoint()
    calls: list[str] = []
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: calls.append("upgrade"))

    def fake_recover() -> list[str]:
        calls.append("recover")
        return []

    monkeypatch.setattr(kb_files, "recover", fake_recover)
    _fake_server(entry, monkeypatch, lambda: calls.append("run"), lambda: calls.append("bind"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert calls == ["bind", "upgrade", "recover", "run"]


def test_recover_failures_are_reported_to_stderr_and_do_not_block_startup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services.library import kb_files

    def boom() -> list[str]:
        raise RuntimeError("journal exploded")

    entry = _load_entrypoint()
    ran: list[str] = []
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: None)
    monkeypatch.setattr(kb_files, "recover", boom)
    _fake_server(entry, monkeypatch, lambda: ran.append("run"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert ran == ["run"]
    assert "journal exploded" in capsys.readouterr().err


def test_reported_recover_problems_are_printed_to_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services.library import kb_files

    entry = _load_entrypoint()
    monkeypatch.setattr(kb_files, "recover", lambda: ["作業日誌 x.json 處理失敗,已保留"])
    entry.recover_knowledge_base()
    assert "x.json" in capsys.readouterr().err


def test_unrecognized_mode_refuses_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = _load_entrypoint()
    monkeypatch.setattr(settings, "MODE", "servr")
    _fake_server(entry, monkeypatch, lambda: pytest.fail("must not start"), lambda: pytest.fail("must not bind"))
    assert entry.serve() == 2


def test_server_mode_without_a_mount_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # 容器忘了掛載資料目錄:拒絕啟動(退出碼 2),而且訊息帶辨認用的字串(冒煙腳本靠它)。
    entry = _load_entrypoint()
    monkeypatch.setattr(settings, "MODE", "server")
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    _fake_server(entry, monkeypatch, lambda: pytest.fail("must not start"), lambda: pytest.fail("must not bind"))
    assert entry.serve() == 2
    assert NOT_A_MOUNT_MARKER in capsys.readouterr().out


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("9123", 9123), (" 9123 ", 9123), ("", None), ("abc", None), ("0", None), ("70000", None)],
)
def test_port_override_falls_back_to_the_default(raw: str, expected: int | None) -> None:
    entry = _load_entrypoint()
    assert entry.resolve_port(raw) == (expected if expected is not None else entry.DEFAULT_PORT)


def test_serve_orders_upgrade_override_kb_recover_vector_recover_then_run(monkeypatch: pytest.MonkeyPatch) -> None:
    # 設定頁的知識庫位置(存在資料庫,所以在 migration 之後)要先於兩個回復載入:回復都用 kb_root() 判斷路徑。
    from app.services import settings as settings_service
    from app.services.index import vector_store
    from app.services.library import kb_files

    entry = _load_entrypoint()
    calls: list[str] = []

    def recording(name: str, result: list[str] | None = None) -> Callable[[], list[str] | None]:
        def call() -> list[str] | None:
            calls.append(name)
            return result

        return call

    monkeypatch.setattr(entry, "upgrade_database_if_present", recording("upgrade"))
    monkeypatch.setattr(kb_files, "recover", recording("kb_files.recover", []))
    monkeypatch.setattr(settings_service, "load_kb_dir_override", recording("load_override"))
    monkeypatch.setattr(vector_store, "recover", recording("vector_store.recover", []))
    _fake_server(entry, monkeypatch, lambda: calls.append("run"), lambda: calls.append("bind"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert calls == ["bind", "upgrade", "load_override", "kb_files.recover", "vector_store.recover", "run"]


def test_a_failing_vector_recover_does_not_block_startup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services.index import vector_store

    def boom() -> list[str]:
        raise RuntimeError("index exploded")

    entry = _load_entrypoint()
    ran: list[str] = []
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: None)
    monkeypatch.setattr(vector_store, "recover", boom)
    _fake_server(entry, monkeypatch, lambda: ran.append("run"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert ran == ["run"]
    assert "index exploded" in capsys.readouterr().err


def test_a_failing_override_load_does_not_block_startup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services import settings as settings_service

    def boom() -> None:
        raise RuntimeError("settings exploded")

    entry = _load_entrypoint()
    ran: list[str] = []
    monkeypatch.setattr(entry, "upgrade_database_if_present", lambda: None)
    monkeypatch.setattr(settings_service, "load_kb_dir_override", boom)
    _fake_server(entry, monkeypatch, lambda: ran.append("run"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert ran == ["run"]
    assert "settings exploded" in capsys.readouterr().err


def test_self_test_passes_and_prints_ok(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) == 0
    out = capsys.readouterr().out
    assert "self-test ok" in out
    assert "numpy" in out and "DPAPI" in out and "google-genai" in out


def test_self_test_names_the_failing_dpapi_step(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.llm import secrets

    def boom(key: str) -> dict[str, str]:
        raise OSError("CryptProtectData failed")

    monkeypatch.setattr(secrets, "protect_key", boom)
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "DPAPI" in out and "self-test ok" not in out


def test_self_test_does_not_start_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = _load_entrypoint()
    _fake_server(entry, monkeypatch, lambda: pytest.fail("must not start"), lambda: pytest.fail("must not bind"))
    assert entry.main(["--self-test"]) == 0


def test_self_test_reports_the_pdf_and_docx_steps(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) == 0
    out = capsys.readouterr().out
    assert "PDF extraction ok" in out and "docx round trip ok" in out


def test_self_test_names_the_pdf_step_when_extraction_returns_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services.documents import extract_pdf
    from app.services.documents.model import ExtractedDoc

    monkeypatch.setattr(extract_pdf, "extract_pdf", lambda data: ExtractedDoc("pdf", []))
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "FAILED at PDF" in out and "self-test ok" not in out


def test_self_test_names_the_docx_step_when_reading_back_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import docx

    def boom() -> object:
        raise KeyError("default.docx template missing")

    monkeypatch.setattr(docx, "Document", boom)
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "FAILED at docx" in out and "self-test ok" not in out


def test_the_embedded_self_test_pdf_is_reproducible_from_the_fixture() -> None:
    from app.services.documents.selftest_pdf import SELFTEST_PDF, SELFTEST_TEXT
    from tests.unit.pdf_fixture import cjk_predefined_pdf

    assert SELFTEST_TEXT == "預算審查會議紀錄在週三舉行"
    assert SELFTEST_PDF == cjk_predefined_pdf("預算審查會議紀錄在週三舉行")


def test_self_test_names_the_pdf_step_when_the_cmap_data_cannot_be_loaded(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """模擬打包版漏收 CMap 資料檔:載入丟錯 → 自測 ④ 失敗(快取清空,否則先前的測試已載入過)。"""
    from pdfminer.cmapdb import CMapDB

    def boom(cls: object, name: str) -> object:
        raise FileNotFoundError(f"cmap data file missing: {name}")

    monkeypatch.setattr(CMapDB, "_cmap_cache", {})
    monkeypatch.setattr(CMapDB, "_umap_cache", {})
    monkeypatch.setattr(CMapDB, "_load_data", classmethod(boom))
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "FAILED at PDF" in out and "self-test ok" not in out


def test_self_test_reports_the_pdf_render_step(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) == 0
    assert "PDF render ok" in capsys.readouterr().out


def _picture(size: int, square: tuple[int, int] | None) -> "Image.Image":
    from PIL import Image

    picture = Image.new("RGB", (size, size), "white")
    if square is not None:
        x, y = square
        picture.paste("black", (x, y, x + 65, y + 65))
    return picture


@pytest.mark.parametrize(
    ("size", "square", "reason"),
    [
        (260, None, "pixel (65, 65)"),  # 整頁全白
        (260, (32, 162), "pixel (65, 65)"),  # 上下顛倒
        (260, (162, 32), "pixel (65, 65)"),  # 左右相反
        (10, None, "size"),
    ],
)
def test_self_test_names_the_render_step_when_the_picture_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    size: int,
    square: tuple[int, int] | None,
    reason: str,
) -> None:
    from app.services.documents import pdf_render

    async def fake(data: bytes, pdf_page: int, dpi: int, rotation: int = 0) -> "Image.Image":
        return _picture(size, square)

    monkeypatch.setattr(pdf_render, "render_page", fake)
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "FAILED at PDF render" in out and reason in out and "self-test ok" not in out


def test_the_render_check_pdf_needs_no_font() -> None:
    """系統字型因機器而異(CI runner 不一定有中文字型):算繪檢查用的 PDF 不可以有任何字型。"""
    from app.services.documents.selftest_render import RENDER_CHECK_PDF

    assert b"/Font" not in RENDER_CHECK_PDF


def test_self_test_names_the_render_step_when_pdfium_cannot_be_loaded(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """模擬打包版少了 pdfium.dll:匯入 `pdf_render` 就失敗,要紅在算繪這一步,不是別的步驟。"""
    import sys

    import app.services.documents as documents

    monkeypatch.setitem(sys.modules, "app.services.documents.pdf_render", None)
    monkeypatch.delattr(documents, "pdf_render", raising=False)
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) != 0
    out = capsys.readouterr().out
    assert "FAILED at PDF render" in out and "self-test ok" not in out


def test_the_spec_bundles_pdfium_and_both_licences(monkeypatch: pytest.MonkeyPatch) -> None:
    """執行 app.spec 本身(PyInstaller 的建置類別換成紀錄器),看交給打包器的清單。打包結果仍要在打包版驗。"""
    backend = ENTRYPOINT.parent
    recorded: dict[str, dict[str, Any]] = {}

    class _Recorder:
        pure = scripts = binaries = datas = None

        def __init__(self, name: str, kwargs: dict[str, Any]) -> None:
            recorded[name] = kwargs
            for key, value in kwargs.items():
                setattr(self, key, value)

    def stub(name: str) -> Callable[..., _Recorder]:
        return lambda *args, **kwargs: _Recorder(name, kwargs)

    monkeypatch.chdir(backend)
    namespace: dict[str, object] = {name: stub(name) for name in ("Analysis", "PYZ", "EXE", "COLLECT")}
    exec(compile((backend / "app.spec").read_text(encoding="utf-8"), "app.spec", "exec"), namespace)

    binaries = [Path(source).name for source, _ in recorded["Analysis"]["binaries"]]
    assert "pdfium.dll" in binaries
    datas = [(Path(source), dest.replace("\\", "/")) for source, dest in recorded["Analysis"]["datas"]]
    dests = [(source.name, dest) for source, dest in datas]
    assert ("version.json", "pypdfium2_raw") in dests and ("version.json", "pypdfium2") in dests
    copied = {dest: source for source, dest in datas if dest.endswith(".dist-info")}
    assert (copied["pypdfium2-5.16.0.dist-info"] / "licenses" / "BUILD_LICENSES" / "pdfium.txt").is_file()
    assert (copied["pillow-13.0.0.dist-info"] / "licenses" / "LICENSE").is_file()
    assert "pdfium.dll" in recorded["COLLECT"]["upx_exclude"]


def test_self_test_reports_the_source_picker_step(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) == 0
    assert "source picker ok" in capsys.readouterr().out


def test_self_test_names_the_source_picker_step_when_the_dialog_cannot_be_created(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.services.source_picker import dialog

    def boom() -> None:
        raise dialog.DialogError("CoCreateInstance failed (HRESULT 0x80040154)")

    monkeypatch.setattr(dialog, "check", boom)
    entry = _load_entrypoint()
    assert entry.main(["--self-test"]) == 1
    out = capsys.readouterr().out
    assert "FAILED at source picker" in out and "self-test ok" not in out
