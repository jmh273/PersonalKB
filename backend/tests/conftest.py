"""測試的共用設定。

🔴 資料目錄環境變數 MUST 在 import app 之前設好:settings 與 engine 是模組層級單例,import 當下就決定了資料庫位置。
這裡指到暫存目錄,測試因此永遠不會碰到開發用的資料庫。
"""

import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_DATA_DIR = tempfile.mkdtemp(prefix="app-test-data-")
os.environ["PKB_DATA_DIR"] = _DATA_DIR
os.environ.pop("PKB_MODE", None)
os.environ.pop("PKB_DATABASE_URL", None)

from app.config import settings  # noqa: E402
from app.db_migrations import upgrade_database  # noqa: E402
from app.main import app  # noqa: E402
from app.version import DATA_DIR_ENV  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """把測試資料庫升級到 head。拿掉這一步,「建立再讀回」的測試 MUST 轉紅(骨架自帶的對照)。"""
    assert upgrade_database(), "migration failed"


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    # base_url 用 127.0.0.1:Host 標頭允許清單永遠放行它。
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as c:
        yield c


@pytest.fixture
def kb_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """知識庫位置指到每個測試自己的暫存資料夾;作業日誌的資料目錄也隔離(資料庫位置在 import 時已固定,不受影響)。"""
    root = tmp_path / "kb"
    monkeypatch.setattr(settings, "KB_DIR", str(root))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))
    return root
