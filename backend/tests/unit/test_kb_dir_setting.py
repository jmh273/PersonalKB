"""知識庫位置可由設定頁變更(design D12):優先序、沒有項目時才能改、不能互為上下層、重啟後載入。"""

from pathlib import Path

import pytest
from httpx import AsyncClient

from app.config import settings
from app.services import settings as settings_service
from app.services.library import kb_location
from app.version import DATA_DIR_ENV
from tests.unit.vt_fixture import import_prefix, make_group, new_category


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))
    monkeypatch.setattr(settings, "KB_DIR", "")


async def kb_dir_of(client: AsyncClient) -> dict[str, object]:
    return dict((await client.get("/api/v1/settings/")).json()["kb_dir"])


async def test_default_location(client: AsyncClient, tmp_path: Path) -> None:
    info = await kb_dir_of(client)
    assert info["source"] == "default"
    assert info["path"] == str(tmp_path / "data" / "KnowledgeBase")
    assert info["item_count"] == 0


async def test_environment_location(client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "KB_DIR", str(tmp_path / "a"))
    info = await kb_dir_of(client)
    assert (info["source"], info["path"]) == ("env", str(tmp_path / "a"))


async def test_changing_the_location_creates_folders_for_existing_categories(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "KB_DIR", str(tmp_path / "a"))
    await new_category(client, "會議")
    assert (tmp_path / "a" / "會議").is_dir()
    response = await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path / "b")})
    assert response.status_code == 200
    assert response.json()["kb_dir"] == {"path": str(tmp_path / "b"), "source": "ui", "item_count": 0}
    assert (tmp_path / "b" / "會議").is_dir()
    await new_category(client, "講座")
    assert (tmp_path / "b" / "講座").is_dir() and not (tmp_path / "a" / "講座").exists()


async def test_relative_path_is_rejected(client: AsyncClient) -> None:
    response = await client.put("/api/v1/settings/kb-dir", json={"path": "kb"})
    assert response.status_code == 400
    assert "完整路徑" in response.json()["detail"]
    assert (await kb_dir_of(client))["source"] == "default"


async def test_nested_locations_are_rejected_both_ways(client: AsyncClient, tmp_path: Path) -> None:
    assert (await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path / "b")})).status_code == 200
    inside = await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path / "b" / "sub")})
    outside = await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path)})
    assert inside.status_code == 400 and outside.status_code == 400
    assert "上層或下層" in inside.json()["detail"]
    assert (await kb_dir_of(client))["path"] == str(tmp_path / "b")


async def test_with_items_the_location_cannot_change(client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "KB_DIR", str(tmp_path / "a"))
    category_id = await new_category(client, "會議")
    for name in ("週會", "月會"):
        make_group(tmp_path / "src", name, lines=["甲"])
        await import_prefix(client, tmp_path / "src", name, category_id)
    response = await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path / "b")})
    assert response.status_code == 409
    assert "2" in response.json()["detail"] and "搬移" in response.json()["detail"]
    info = await kb_dir_of(client)
    assert (info["source"], info["path"], info["item_count"]) == ("env", str(tmp_path / "a"), 2)
    assert not (tmp_path / "b").exists()


async def test_the_ui_value_is_persisted_and_loaded_at_startup(client: AsyncClient, tmp_path: Path) -> None:
    assert (await client.put("/api/v1/settings/kb-dir", json={"path": str(tmp_path / "b")})).status_code == 200
    kb_location.set_override(None)  # 模擬重新啟動:行程內覆寫值消失
    assert kb_location.kb_root() == tmp_path / "data" / "KnowledgeBase"
    settings_service.load_kb_dir_override()
    assert kb_location.kb_root() == tmp_path / "b"
    assert kb_location.kb_source() == "ui"
