import os
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.config import settings
from app.database import async_session_factory
from app.models import Item
from app.version import DATA_DIR_ENV
from tests.unit.vt_fixture import import_prefix, make_group, new_category

URL = "/api/v1/categories/"


async def _create(client: AsyncClient, name: str) -> int:
    response = await client.post(URL, json={"name": name})
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def test_created_category_is_readable_again_and_has_its_folder(
    client: AsyncClient, kb_dir: Path
) -> None:
    created = await client.post(URL, json={"name": "rt-會議"})
    assert created.status_code == 201
    category_id = created.json()["id"]

    # 重新讀取,不只信 POST 的回應
    fetched = await client.get(f"{URL}{category_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "rt-會議"
    listed = await client.get(URL)
    assert category_id in [row["id"] for row in listed.json()]
    assert (kb_dir / "rt-會議").is_dir()


async def test_existing_folder_is_reused_and_its_files_stay(client: AsyncClient, kb_dir: Path) -> None:
    (kb_dir / "rt-講座").mkdir(parents=True)
    (kb_dir / "rt-講座" / "舊檔.txt").write_text("keep", encoding="utf-8")
    await _create(client, "rt-講座")
    assert (kb_dir / "rt-講座" / "舊檔.txt").read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize(
    ("name", "fragment"),
    [("A/B", "不能用的字元"), (".index", "開頭")],
)
async def test_invalid_name_is_400_with_the_rule_and_creates_no_folder(
    client: AsyncClient, kb_dir: Path, name: str, fragment: str
) -> None:
    response = await client.post(URL, json={"name": name})
    assert response.status_code == 400
    assert fragment in response.json()["detail"]
    assert not kb_dir.exists() or list(kb_dir.iterdir()) == []


async def test_name_differing_only_in_case_is_409(client: AsyncClient, kb_dir: Path) -> None:
    await _create(client, "rt-Work")
    response = await client.post(URL, json={"name": "rt-work"})
    assert response.status_code == 409
    assert "同名" in response.json()["detail"]
    assert [p.name for p in kb_dir.iterdir()] == ["rt-Work"]


async def test_rename_moves_the_folder_with_its_files(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "rt-舊名")
    (kb_dir / "rt-舊名" / "週會.audio.mp3").write_bytes(b"mp3")
    response = await client.patch(f"{URL}{category_id}", json={"name": "rt-新名"})
    assert response.status_code == 200
    assert response.json()["name"] == "rt-新名"
    assert not (kb_dir / "rt-舊名").exists()
    assert (kb_dir / "rt-新名" / "週會.audio.mp3").read_bytes() == b"mp3"
    assert (await client.get(f"{URL}{category_id}")).json()["name"] == "rt-新名"


async def test_rename_that_only_changes_case_succeeds(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "rt-case")
    response = await client.patch(f"{URL}{category_id}", json={"name": "rt-CASE"})
    assert response.status_code == 200
    assert [p.name for p in kb_dir.iterdir()] == ["rt-CASE"]
    assert (await client.get(f"{URL}{category_id}")).json()["name"] == "rt-CASE"


async def test_audio_is_still_playable_after_the_category_is_renamed(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    category_id = await new_category(client, "ra-舊名")
    src = tmp_path / "src"
    paths = make_group(src, "ra-週會", lines=("你好", "世界"))
    item_id = await import_prefix(client, src, "ra-週會", category_id)
    assert (await client.patch(f"{URL}{category_id}", json={"name": "ra-新名"})).status_code == 200
    response = await client.get(f"/api/v1/items/{item_id}/audio")
    assert response.status_code == 200
    assert response.content == paths["audio"].read_bytes()


async def test_folder_rename_failure_keeps_name_and_folder(
    client: AsyncClient, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    category_id = await _create(client, "rt-原名")

    def locked(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise PermissionError("資料夾被別的程式使用中")

    with monkeypatch.context() as patch:
        patch.setattr("app.services.library.kb_files.os.rename", locked)
        response = await client.patch(f"{URL}{category_id}", json={"name": "rt-想改的名"})
    assert response.status_code == 409
    assert "被別的程式使用中" in response.json()["detail"]
    assert (await client.get(f"{URL}{category_id}")).json()["name"] == "rt-原名"
    assert (kb_dir / "rt-原名").is_dir()
    assert not (kb_dir / "rt-想改的名").exists()


async def _add_items(category_id: int, titles: list[str]) -> None:
    async with async_session_factory() as session:
        for title in titles:
            session.add(Item(kind="recording", category_id=category_id, title=title, title_key=title))
        await session.commit()


async def test_delete_is_blocked_while_items_exist(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "rt-有資料")
    await _add_items(category_id, ["甲", "乙"])
    response = await client.delete(f"{URL}{category_id}")
    assert response.status_code == 409
    assert "2" in response.json()["detail"]
    assert (await client.get(f"{URL}{category_id}")).status_code == 200
    assert (kb_dir / "rt-有資料").is_dir()


async def test_delete_is_blocked_by_foreign_files_and_names_them(
    client: AsyncClient, kb_dir: Path
) -> None:
    category_id = await _create(client, "rt-有雜物")
    note = kb_dir / "rt-有雜物" / "筆記.docx"
    note.write_bytes(b"docx")
    response = await client.delete(f"{URL}{category_id}")
    assert response.status_code == 409
    assert "筆記.docx" in response.json()["detail"]
    assert note.read_bytes() == b"docx"
    assert (await client.get(f"{URL}{category_id}")).status_code == 200


async def test_empty_category_is_deleted_with_its_folder(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "rt-空的")
    response = await client.delete(f"{URL}{category_id}")
    assert response.status_code == 204
    assert (await client.get(f"{URL}{category_id}")).status_code == 404
    assert not (kb_dir / "rt-空的").exists()


async def test_relative_kb_dir_is_503_and_creates_nothing(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "KB_DIR", "kb")
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    response = await client.post(URL, json={"name": "rt-不該建立"})
    assert response.status_code == 503
    assert "完整路徑" in response.json()["detail"]
    assert list(tmp_path.iterdir()) == []
    names = [row["name"] for row in (await client.get(URL)).json()]
    assert "rt-不該建立" not in names


async def test_list_is_sorted_by_name_and_carries_item_count(
    client: AsyncClient, kb_dir: Path
) -> None:
    bravo = await _create(client, "sort-Bravo")
    alpha = await _create(client, "sort-alpha")
    await _add_items(bravo, ["x"])
    rows = [row for row in (await client.get(URL)).json() if row["name"].startswith("sort-")]
    # 不分大小寫排序:alpha 在 Bravo 之前(逐字元比大小寫的話 B 會排在 a 之前)
    assert rows == [
        {"id": alpha, "name": "sort-alpha", "item_count": 0, "has_graph": False},
        {"id": bravo, "name": "sort-Bravo", "item_count": 1, "has_graph": False},
    ]


async def test_unknown_category_is_404(client: AsyncClient, kb_dir: Path) -> None:
    assert (await client.get(f"{URL}999999")).status_code == 404
    assert (await client.delete(f"{URL}999999")).status_code == 404


# --- 概念圖(knowledge-graph 3.5) ---

GRAPH_BYTES = (
    '{"format":"pkb-concept-graph","version":1,"concepts":[{"id":"a","label":"甲"}]}'.encode()
)


async def _put_graph(client: AsyncClient, category_id: int) -> None:
    response = await client.put(
        f"{URL}{category_id}/graph", content=GRAPH_BYTES, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 200, response.text


async def test_has_graph_is_true_only_for_categories_with_a_graph_file(client: AsyncClient, kb_dir: Path) -> None:
    with_graph = await _create(client, "kg-中醫")
    without = await _create(client, "kg-會議")
    await _put_graph(client, with_graph)
    rows = {row["name"]: row for row in (await client.get(URL)).json() if row["name"].startswith("kg-")}
    assert rows["kg-中醫"]["has_graph"] is True
    assert rows["kg-會議"]["has_graph"] is False
    assert (await client.get(f"{URL}{with_graph}")).json()["has_graph"] is True
    assert (await client.get(f"{URL}{without}")).json()["has_graph"] is False


async def test_create_and_rename_responses_carry_has_graph(client: AsyncClient, kb_dir: Path) -> None:
    (kb_dir / "kg-舊資料夾").mkdir(parents=True)
    (kb_dir / "kg-舊資料夾" / ".pkb-graph.json").write_bytes(GRAPH_BYTES)
    created = await client.post(URL, json={"name": "kg-舊資料夾"})
    assert created.status_code == 201
    assert created.json()["has_graph"] is True  # 沿用既有資料夾,資料夾內已有概念圖
    plain = await client.post(URL, json={"name": "kg-新"})
    assert plain.json()["has_graph"] is False
    renamed = await client.patch(f"{URL}{plain.json()['id']}", json={"name": "kg-新改"})
    assert renamed.status_code == 200
    assert renamed.json()["has_graph"] is False


async def test_list_with_a_relative_kb_location_still_answers_with_all_false(
    client: AsyncClient, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _create(client, "kg-位置")
    monkeypatch.setattr(settings, "KB_DIR", "relative\\kb")
    response = await client.get(URL)
    assert response.status_code == 200
    rows = response.json()
    assert rows and all(row["has_graph"] is False for row in rows)
    single = await client.get(f"{URL}{rows[0]['id']}")
    assert single.status_code == 200 and single.json()["has_graph"] is False


async def test_delete_of_an_empty_category_with_a_graph_is_blocked_and_names_the_graph(
    client: AsyncClient, kb_dir: Path
) -> None:
    category_id = await _create(client, "中醫")
    await _put_graph(client, category_id)
    response = await client.delete(f"{URL}{category_id}")
    assert response.status_code == 409
    assert response.json()["detail"] == "分類「中醫」有概念圖,請先到「概念圖」頁刪除概念圖"
    assert (kb_dir / "中醫" / ".pkb-graph.json").read_bytes() == GRAPH_BYTES
    assert (await client.get(f"{URL}{category_id}")).status_code == 200
    # 先刪概念圖就能刪分類
    assert (await client.delete(f"{URL}{category_id}/graph")).status_code == 204
    assert (await client.delete(f"{URL}{category_id}")).status_code == 204
    assert not (kb_dir / "中醫").exists()


async def test_delete_with_items_and_a_graph_reports_the_items_first(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "kg-又有資料")
    await _add_items(category_id, ["甲"])
    await _put_graph(client, category_id)
    response = await client.delete(f"{URL}{category_id}")
    assert response.status_code == 409
    assert "1 筆資料" in response.json()["detail"]
    assert "概念圖" not in response.json()["detail"]
    assert (kb_dir / "kg-又有資料" / ".pkb-graph.json").exists()


async def test_rename_carries_the_graph_along_with_the_folder(client: AsyncClient, kb_dir: Path) -> None:
    category_id = await _create(client, "kg-舊名")
    await _put_graph(client, category_id)
    renamed = await client.patch(f"{URL}{category_id}", json={"name": "kg-新名"})
    assert renamed.status_code == 200
    assert renamed.json()["has_graph"] is True
    assert (kb_dir / "kg-新名" / ".pkb-graph.json").read_bytes() == GRAPH_BYTES
    assert not (kb_dir / "kg-舊名").exists()
    assert (await client.get(f"{URL}{category_id}/graph")).status_code == 200
