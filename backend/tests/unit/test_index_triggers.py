"""自動補算的觸發點(design D6):匯入、覆寫更新、移動、分類改名成功後 kick 受影響的項目;失敗與刪除不 kick。

以 monkeypatch 記錄 `jobs.kick` 的參數(不真的跑索引工作)。
"""

from collections.abc import Collection
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.database import async_session_factory
from app.models import ItemIndex
from app.services.index import jobs
from tests.unit.doc_helpers import import_doc, import_docs, write_doc
from tests.unit.pdf_fixture import ascii_pdf, blank_pdf
from tests.unit.vt_fixture import make_group, new_category

KEY = "k" * 35 + "WXYZ"


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


@pytest.fixture
def kicks(monkeypatch: pytest.MonkeyPatch) -> list[list[int]]:
    recorded: list[list[int]] = []

    def record(item_ids: Collection[int]) -> None:
        recorded.append(sorted(item_ids))

    monkeypatch.setattr(jobs, "kick", record)
    return recorded


def flat(kicks: list[list[int]]) -> list[int]:
    return sorted(i for call in kicks for i in call)


async def import_one(client: AsyncClient, tmp_path: Path, prefix: str, category_id: int) -> int:
    folder = tmp_path / "src"
    make_group(folder, prefix, lines=["好內容", "乙"])
    response = await client.post(
        "/api/v1/imports/", json={"source_dir": str(folder), "prefixes": [prefix], "category_id": category_id}
    )
    assert response.status_code == 200, response.text
    return int(response.json()[0]["item_id"])


async def test_import_kicks_the_new_item(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    item_id = await import_one(client, tmp_path, "週會", await new_category(client, "會議"))
    assert flat(kicks) == [item_id]


async def test_a_failed_group_is_not_kicked(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    category_id = await new_category(client, "會議")
    folder = tmp_path / "src"
    make_group(folder, "好的", lines=["甲"])
    response = await client.post(
        "/api/v1/imports/",
        json={"source_dir": str(folder), "prefixes": ["好的", "不存在的"], "category_id": category_id},
    )
    results = response.json()
    good = next(r for r in results if r["prefix"] == "好的")
    bad = next(r for r in results if r["prefix"] == "不存在的")
    assert good["error"] is None and bad["error"] is not None
    assert flat(kicks) == [good["item_id"]]


async def test_update_from_source_kicks_the_item(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    item_id = await import_one(client, tmp_path, "週會", await new_category(client, "會議"))
    kicks.clear()
    (tmp_path / "src" / "週會.polished.txt").write_bytes("﻿全新的內容\r\n".encode())
    assert (await client.post(f"/api/v1/items/{item_id}/update-from-source")).status_code == 200
    assert flat(kicks) == [item_id]


async def test_moving_an_item_kicks_it(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    meeting = await new_category(client, "會議")
    lecture = await new_category(client, "講座")
    item_id = await import_one(client, tmp_path, "週會", meeting)
    kicks.clear()
    assert (await client.patch(f"/api/v1/items/{item_id}", json={"category_id": lecture})).status_code == 200
    assert flat(kicks) == [item_id]


async def test_renaming_a_category_kicks_all_its_items(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    meeting = await new_category(client, "會議")
    other = await new_category(client, "別的")
    first = await import_one(client, tmp_path, "週會", meeting)
    second = await import_one(client, tmp_path, "月會", meeting)
    await import_one(client, tmp_path, "閒聊", other)
    kicks.clear()
    assert (await client.patch(f"/api/v1/categories/{meeting}", json={"name": "例會"})).status_code == 200
    assert flat(kicks) == sorted([first, second])


async def test_deleting_an_item_does_not_kick(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    item_id = await import_one(client, tmp_path, "週會", await new_category(client, "會議"))
    kicks.clear()
    assert (await client.delete(f"/api/v1/items/{item_id}")).status_code == 204
    assert flat(kicks) == []


async def test_rejected_move_does_not_kick(client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]) -> None:
    item_id = await import_one(client, tmp_path, "週會", await new_category(client, "會議"))
    kicks.clear()
    assert (await client.patch(f"/api/v1/items/{item_id}", json={"category_id": 999999})).status_code == 404
    assert flat(kicks) == []


async def test_saving_the_key_retries_only_items_that_failed_for_key_reasons(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]
) -> None:
    category_id = await new_category(client, "會議")
    ids = [await import_one(client, tmp_path, name, category_id) for name in ("一", "二", "三", "四")]
    codes = ["no_key", "invalid_key", "key_unreadable", "network"]
    async with async_session_factory() as db:
        for item_id, code in zip(ids, codes, strict=True):
            db.add(ItemIndex(item_id=item_id, segmenter="recording/1", source_sha256="x", error_code=code, error_message="m"))
        await db.commit()
    kicks.clear()
    assert (await client.put("/api/v1/settings/key", json={"key": KEY})).status_code == 200
    assert flat(kicks) == sorted(ids[:3])


# --- 文件(階段 4):匯入與更新成功才 kick ---


async def test_document_import_kicks_only_the_successful_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]
) -> None:
    category_id = await new_category(client, "講義")
    write_doc(tmp_path / "docs", "a.pdf", ascii_pdf(["Budget review on Wednesday"]))
    write_doc(tmp_path / "docs", "b.pdf", blank_pdf(2))
    results = await import_docs(client, tmp_path / "docs", ["a.pdf", "b.pdf"], category_id)
    a_id = next(int(str(r["item_id"])) for r in results if r["name"] == "a.pdf")
    assert kicks == [[a_id]]


async def test_document_update_kicks_on_success_and_not_on_failure(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, kicks: list[list[int]]
) -> None:
    category_id = await new_category(client, "講義")
    md = write_doc(tmp_path / "docs", "c.md", "舊內容".encode())
    pdf = write_doc(tmp_path / "docs", "a.pdf", ascii_pdf(["Budget review on Wednesday"]))
    md_id = await import_doc(client, tmp_path / "docs", "c.md", category_id)
    pdf_id = await import_doc(client, tmp_path / "docs", "a.pdf", category_id)
    kicks.clear()
    md.write_bytes("新內容".encode())
    assert (await client.post(f"/api/v1/items/{md_id}/update-from-source")).status_code == 200
    assert kicks == [[md_id]]
    kicks.clear()
    pdf.write_bytes(blank_pdf(2))  # 來源變成掃描檔:更新失敗
    assert (await client.post(f"/api/v1/items/{pdf_id}/update-from-source")).status_code == 409
    assert kicks == []
