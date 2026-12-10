"""進入點(__main__.py)的守門。

進入點的檔名是 __main__,不能以一般方式 import,所以用檔案路徑載入。
這幾條守的是「打包版專屬」的失敗形態:開發模式與其他單元測試完全正常、只有建好的執行檔壞掉。
"""

import ast
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from app.config import settings
from app.startup_checks import NOT_A_MOUNT_MARKER
from app.version import DATA_DIR_ENV, VERSION

ENTRYPOINT = Path(__file__).resolve().parents[2] / "__main__.py"


def _load_entrypoint() -> ModuleType:
    spec = importlib.util.spec_from_file_location("entrypoint_under_test", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: calls.append("run"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert calls == ["upgrade", "run"]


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
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: calls.append("run"))
    monkeypatch.setattr(entry, "schedule_browser_open", lambda _port: False)
    assert entry.serve() == 0
    assert calls == ["upgrade", "recover", "run"]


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
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: ran.append("run"))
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
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: pytest.fail("must not start"))
    assert entry.serve() == 2


def test_server_mode_without_a_mount_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # 容器忘了掛載資料目錄:拒絕啟動(退出碼 2),而且訊息帶辨認用的字串(冒煙腳本靠它)。
    entry = _load_entrypoint()
    monkeypatch.setattr(settings, "MODE", "server")
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: pytest.fail("must not start"))
    assert entry.serve() == 2
    assert NOT_A_MOUNT_MARKER in capsys.readouterr().out


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("9123", 9123), (" 9123 ", 9123), ("", None), ("abc", None), ("0", None), ("70000", None)],
)
def test_port_override_falls_back_to_the_default(raw: str, expected: int | None) -> None:
    entry = _load_entrypoint()
    assert entry.resolve_port(raw) == (expected if expected is not None else entry.DEFAULT_PORT)
