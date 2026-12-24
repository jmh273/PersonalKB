"""測試的共用設定。

🔴 資料目錄環境變數 MUST 在 import app 之前設好:settings 與 engine 是模組層級單例,import 當下就決定了資料庫位置。
這裡指到暫存目錄,測試因此永遠不會碰到開發用的資料庫。
"""

import os
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

_DATA_DIR = tempfile.mkdtemp(prefix="app-test-data-")
os.environ["PKB_DATA_DIR"] = _DATA_DIR
os.environ.pop("PKB_MODE", None)
os.environ.pop("PKB_DATABASE_URL", None)

from app.config import settings  # noqa: E402
from app.database import async_session_factory  # noqa: E402
from app.db_migrations import upgrade_database  # noqa: E402
from app.llm.deps import set_gateway_override  # noqa: E402
from app.llm.gateway import LlmGateway  # noqa: E402
from app.llm.transport import GeminiTransport  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AppSetting,
    Category,
    Item,
    ItemFile,
    ItemIndex,
    LlmUsage,
    Segment,
)
from app.services.components import installer  # noqa: E402
from app.services.documents.recognition import worker as recognition_worker  # noqa: E402
from app.services.index import jobs, state  # noqa: E402
from app.services.library import kb_location  # noqa: E402
from app.services.ocr import service as ocr_service  # noqa: E402
from app.services.qa import ask as ask_service  # noqa: E402
from app.services.source_picker import dialog as picker_dialog  # noqa: E402
from app.services.source_picker import service as picker_service  # noqa: E402
from app.version import DATA_DIR_ENV  # noqa: E402
from tests.fakes.fake_transport import FakeTransport  # noqa: E402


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


@pytest.fixture(autouse=True)
def forbid_real_gemini(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """🔴 守門「測試不打真 API」(design D8):建立真 Gemini 用戶端就立即失敗,不會變成網路錯誤或真的花錢。

    也在每個測試結束時還原閘道的替換,避免上一個測試的假傳輸層漏進下一個。
    """

    def refuse(self: GeminiTransport, api_key: str) -> object:
        raise AssertionError("測試中不得呼叫真 Gemini API:請改用 tests/fakes 的假傳輸層")

    monkeypatch.setattr(GeminiTransport, "_new_client", refuse)
    yield
    set_gateway_override(None)


@pytest.fixture(autouse=True)
def forbid_real_file_dialog(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """🔴 守門「測試不開真視窗」(import-source-picker D8):開窗就立即失敗,不會跳在開發者的桌面上。

    要驗服務的測試自己換上假對話框。
    """

    def refuse(spec: object) -> list[str]:
        raise AssertionError("測試中不得開真的選擇視窗:請換上假對話框")

    monkeypatch.setattr(picker_dialog, "run", refuse)
    picker_service.reset()
    yield
    picker_service.reset()


@pytest.fixture(autouse=True)
def isolate_runtime_state(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """行程內狀態不跨測試:索引工作、向量快取、設定頁的知識庫位置覆寫、元件工作與子行程。

    匯入、移動等路徑成功後會 `jobs.kick(...)` 在背景算向量;一般測試不該被背景工作打擾,所以預設把 `kick`
    換成什麼都不做。要驗索引工作本身的測試請求 `real_index_jobs` 這個 fixture(不換)。
    """
    jobs.reset()
    installer.reset()
    ocr_service.reset()
    state.reset_caches()
    ask_service.reset_caches()
    kb_location.set_override(None)
    if "real_index_jobs" not in request.fixturenames:
        monkeypatch.setattr(jobs, "kick", lambda item_ids: None)
    yield
    jobs.reset()
    installer.reset()
    ocr_service.reset()
    state.reset_caches()
    ask_service.reset_caches()
    kb_location.set_override(None)


@pytest.fixture
def real_index_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    """索引工作用真的;重試等待改成 0 秒。"""

    async def no_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr(jobs, "retry_sleep", no_sleep)


@pytest.fixture
def fake_transport() -> FakeTransport:
    """假傳輸層,並讓閘道(含索引工作)使用它。"""
    transport = FakeTransport()
    set_gateway_override(LlmGateway(transport, async_session_factory))
    return transport


@pytest.fixture
async def clean_db() -> AsyncIterator[None]:
    """清空知識庫與索引相關的資料表(測試資料庫在整個 session 共用,依賴「全部項目」的測試要先清)。"""

    async def purge() -> None:
        async with async_session_factory() as db:
            for model in (Segment, ItemIndex, ItemFile, Item, Category, AppSetting, LlmUsage):
                await db.execute(delete(model))
            await db.commit()

    await purge()
    state.reset_caches()
    ask_service.reset_caches()
    yield
    await purge()
    state.reset_caches()
    ask_service.reset_caches()


@pytest.fixture(autouse=True)
def isolate_recognition() -> Iterator[None]:
    """辨識工作的行程內狀態不跨測試(佇列、停下原因、使用中集合)。"""
    recognition_worker.reset()
    yield
    recognition_worker.reset()
