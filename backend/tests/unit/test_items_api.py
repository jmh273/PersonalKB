import hashlib
import os
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.database import async_session_factory
from app.models import Item, ItemFile
from app.services.library import kb_files
from app.services.library.names import name_key
from tests.unit.vt_fixture import (
    aligned_cues,
    import_prefix,
    make_group,
    new_category,
    snapshot_folder,
)

ITEMS = "/api/v1/items/"
LINES = ("你好", "世界")


def _hashes(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}


def _journal_is_empty() -> bool:
    directory = kb_files.journal_dir()
    return not directory.exists() or list(directory.iterdir()) == []


async def _full_item(
    client: AsyncClient, tmp_path: Path, category_id: int, prefix: str, *, srcdir: str = "src", **kwargs: object
) -> tuple[int, Path]:
    src = tmp_path / srcdir
    make_group(src, prefix, lines=LINES, cues=aligned_cues(LINES), **kwargs)  # type: ignore[arg-type]
    return await import_prefix(client, src, prefix, category_id), src


async def test_list_filters_by_category_orders_by_recorded_at_and_nulls_the_duration(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat_a = await new_category(client, "list-A")
    cat_b = await new_category(client, "list-B")
    src = tmp_path / "src"
    make_group(src, "list-舊", manifest={"started_at": "2026-01-02T10:00:00", "total_duration_s": 60.0})
    make_group(src, "list-新", manifest={"started_at": "2026-03-04T10:00:00"})  # 沒有長度、沒有 SRT
    make_group(src, "list-另一類", manifest={"started_at": "2026-02-01T10:00:00"})
    old_id = await import_prefix(client, src, "list-舊", cat_a)
    new_id = await import_prefix(client, src, "list-新", cat_a)
    other_id = await import_prefix(client, src, "list-另一類", cat_b)

    in_a = (await client.get(ITEMS, params={"category_id": cat_a})).json()
    assert [row["id"] for row in in_a] == [new_id, old_id]  # 2026-03-04 在 2026-01-02 之前
    assert in_a[0]["duration_s"] is None
    assert in_a[1]["duration_s"] == 60.0
    in_b = (await client.get(ITEMS, params={"category_id": cat_b})).json()
    assert [row["id"] for row in in_b] == [other_id]
    everything = [row["id"] for row in (await client.get(ITEMS)).json()]
    assert {new_id, old_id, other_id} <= set(everything)


async def test_move_puts_all_files_in_the_new_folder(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    cat_a = await new_category(client, "mv-A")
    cat_b = await new_category(client, "mv-B")
    item_id, _ = await _full_item(client, tmp_path, cat_a, "mv-週會")
    before = _hashes(kb_dir / "mv-A")
    response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": cat_b})
    assert response.status_code == 200, response.text
    assert response.json()["category_id"] == cat_b
    assert response.json()["title"] == "mv-週會"
    assert _hashes(kb_dir / "mv-B") == before
    assert list((kb_dir / "mv-A").iterdir()) == []
    assert (await client.get(f"{ITEMS}{item_id}")).json()["category_id"] == cat_b
    assert _journal_is_empty()


async def test_move_conflict_renames_the_title_and_leaves_the_other_item_untouched(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat_a = await new_category(client, "mc-A")
    cat_b = await new_category(client, "mc-B")
    _, _ = await _full_item(client, tmp_path, cat_b, "mc-週會", srcdir="srcB")
    b_before = _hashes(kb_dir / "mc-B")
    item_id, _ = await _full_item(client, tmp_path, cat_a, "mc-週會", srcdir="srcA")
    response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": cat_b})
    assert response.status_code == 200
    assert response.json()["title"] == "mc-週會 (2)"
    names = sorted(p.name for p in (kb_dir / "mc-B").iterdir())
    assert names == sorted(
        [*b_before, "mc-週會 (2).audio.mp3", "mc-週會 (2).polished.srt", "mc-週會 (2).polished.txt"]
    )
    assert {k: v for k, v in _hashes(kb_dir / "mc-B").items() if k in b_before} == b_before


async def test_move_failing_on_the_second_file_puts_everything_back(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_a = await new_category(client, "mf-A")
    cat_b = await new_category(client, "mf-B")
    item_id, _ = await _full_item(client, tmp_path, cat_a, "mf-週會")
    before = _hashes(kb_dir / "mf-A")
    calls: list[int] = []
    real_rename = os.rename

    def fail_second(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> None:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("檔案被占用")
        real_rename(a, b)

    with monkeypatch.context() as patch:
        patch.setattr("app.services.library.kb_files.os.rename", fail_second)
        response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": cat_b})
    assert response.status_code == 409
    assert "mf-週會.polished.srt" in response.json()["detail"]  # 角色順序:audio、srt、txt,第 2 個是 SRT
    assert _hashes(kb_dir / "mf-A") == before
    assert list((kb_dir / "mf-B").iterdir()) == []
    assert (await client.get(f"{ITEMS}{item_id}")).json()["category_id"] == cat_a
    assert _journal_is_empty()


async def test_delete_removes_the_files_and_leaves_the_source_alone(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "del-A")
    item_id, src = await _full_item(client, tmp_path, cat, "del-週會")
    source_before = snapshot_folder(src)
    response = await client.delete(f"{ITEMS}{item_id}")
    assert response.status_code == 204
    assert (await client.get(f"{ITEMS}{item_id}")).status_code == 404
    assert list((kb_dir / "del-A").iterdir()) == []
    assert snapshot_folder(src) == source_before
    assert _journal_is_empty()


async def test_delete_with_a_locked_mp3_keeps_the_item_and_all_files(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = await new_category(client, "dl-A")
    item_id, _ = await _full_item(client, tmp_path, cat, "dl-週會")
    before = _hashes(kb_dir / "dl-A")
    real_rename = os.rename

    def lock_mp3(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> None:
        if str(a).endswith(".audio.mp3"):
            raise OSError("正在播放")
        real_rename(a, b)

    with monkeypatch.context() as patch:
        patch.setattr("app.services.library.kb_files.os.rename", lock_mp3)
        response = await client.delete(f"{ITEMS}{item_id}")
    assert response.status_code == 409
    assert "dl-週會.audio.mp3" in response.json()["detail"]
    assert (await client.get(f"{ITEMS}{item_id}")).status_code == 200
    assert _hashes(kb_dir / "dl-A") == before
    assert _journal_is_empty()


# --- 字幕 ---


async def test_transcript_returns_cues_in_srt_order(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    cat = await new_category(client, "tr-A")
    item_id, _ = await _full_item(client, tmp_path, cat, "tr-週會")
    body = (await client.get(f"{ITEMS}{item_id}/transcript")).json()
    assert body == {
        "cues": [
            {"start_ms": 0, "end_ms": 800, "text": "你好"},
            {"start_ms": 1000, "end_ms": 1800, "text": "世界"},
        ],
        "lines": ["你好", "世界"],
    }


async def test_transcript_cues_follow_the_srt_even_when_the_txt_is_not_aligned(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "tn-A")
    src = tmp_path / "src"
    make_group(src, "tn-週會", lines=("甲", "乙"), cues=[(0, 500, "甲"), (600, 900, "丙")])
    item_id = await import_prefix(client, src, "tn-週會", cat)
    assert (await client.get(f"{ITEMS}{item_id}")).json()["timed"] is False
    body = (await client.get(f"{ITEMS}{item_id}/transcript")).json()
    assert [c["text"] for c in body["cues"]] == ["甲", "丙"]
    assert body["lines"] == ["甲", "乙"]


async def test_transcript_with_time_going_backwards_has_no_cues(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "tb-A")
    src = tmp_path / "src"
    make_group(src, "tb-週會", lines=("甲", "乙", "丙"), cues=[(0, 1000, "甲"), (5000, 6000, "乙"), (3000, 4000, "丙")])
    item_id = await import_prefix(client, src, "tb-週會", cat)
    body = (await client.get(f"{ITEMS}{item_id}/transcript")).json()
    assert body == {"cues": None, "lines": ["甲", "乙", "丙"]}


async def test_transcript_without_srt_has_no_cues(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    cat = await new_category(client, "tw-A")
    src = tmp_path / "src"
    make_group(src, "tw-週會", lines=LINES)
    item_id = await import_prefix(client, src, "tw-週會", cat)
    body = (await client.get(f"{ITEMS}{item_id}/transcript")).json()
    assert body == {"cues": None, "lines": ["你好", "世界"]}


async def test_unknown_item_is_404(client: AsyncClient, kb_dir: Path) -> None:
    assert (await client.get(f"{ITEMS}999999")).status_code == 404
    assert (await client.get(f"{ITEMS}999999/transcript")).status_code == 404
    assert (await client.delete(f"{ITEMS}999999")).status_code == 404


# --- 知識庫內的檔案壞掉或不見 ---


async def test_transcript_with_undecodable_txt_is_409_naming_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "bt-A")
    item_id, _ = await _full_item(client, tmp_path, cat, "bt-週會")
    txt = kb_dir / "bt-A" / "bt-週會.polished.txt"
    txt.write_bytes(b"\x81\x20\xfe")
    response = await client.get(f"{ITEMS}{item_id}/transcript")
    assert response.status_code == 409, response.text
    assert "bt-週會.polished.txt" in response.json()["detail"]
    assert "文字編碼無法辨識" in response.json()["detail"]


async def test_transcript_with_undecodable_srt_falls_back_to_lines_only(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "bs-A")
    item_id, _ = await _full_item(client, tmp_path, cat, "bs-週會")
    (kb_dir / "bs-A" / "bs-週會.polished.srt").write_bytes(b"\x81\x20\xfe")
    response = await client.get(f"{ITEMS}{item_id}/transcript")
    assert response.status_code == 200, response.text
    assert response.json() == {"cues": None, "lines": ["你好", "世界"]}


async def test_audio_missing_from_the_kb_is_404_naming_the_file(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat = await new_category(client, "ba-A")
    item_id, _ = await _full_item(client, tmp_path, cat, "ba-週會")
    (kb_dir / "ba-A" / "ba-週會.audio.mp3").unlink()
    response = await client.get(f"{ITEMS}{item_id}/audio")
    assert response.status_code == 404, response.text
    assert "ba-週會.audio.mp3" in response.json()["detail"]


async def _document_item(category_id: int, folder: Path, title: str, data: bytes = b"%PDF-fixture") -> int:
    """以 service 層直接寫一筆 kind='document'、一列 original_pdf 的項目,並在分類資料夾放 `<標題>.pdf`。"""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{title}.pdf").write_bytes(data)
    async with async_session_factory() as session:
        item = Item(kind="document", category_id=category_id, title=title, title_key=name_key(title))
        item.files.append(
            ItemFile(role="original_pdf", size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        )
        session.add(item)
        await session.commit()
        return item.id


async def test_move_document_takes_its_original_file_along(client: AsyncClient, kb_dir: Path) -> None:
    cat_a = await new_category(client, "doc-mv-講義")
    cat_b = await new_category(client, "doc-mv-專案")
    item_id = await _document_item(cat_a, kb_dir / "doc-mv-講義", "報告")
    response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": cat_b})
    assert response.status_code == 200, response.text
    assert response.json()["category_id"] == cat_b
    assert (kb_dir / "doc-mv-專案" / "報告.pdf").read_bytes() == b"%PDF-fixture"
    assert not (kb_dir / "doc-mv-講義" / "報告.pdf").exists()
    assert _journal_is_empty()


async def test_move_document_into_a_category_with_a_recording_of_the_same_title_renames_it(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    cat_a = await new_category(client, "doc-mc-A")
    cat_b = await new_category(client, "doc-mc-B")
    await _full_item(client, tmp_path, cat_b, "報告")
    item_id = await _document_item(cat_a, kb_dir / "doc-mc-A", "報告")
    response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": cat_b})
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "報告 (2)"
    assert (kb_dir / "doc-mc-B" / "報告 (2).pdf").is_file()
    assert (kb_dir / "doc-mc-B" / "報告.polished.txt").is_file()  # 錄音的檔沒被動
    assert not (kb_dir / "doc-mc-A" / "報告.pdf").exists()


async def test_delete_document_removes_its_original_file(client: AsyncClient, kb_dir: Path) -> None:
    cat = await new_category(client, "doc-del-講義")
    item_id = await _document_item(cat, kb_dir / "doc-del-講義", "報告")
    response = await client.delete(f"{ITEMS}{item_id}")
    assert response.status_code == 204
    assert not (kb_dir / "doc-del-講義" / "報告.pdf").exists()
    assert list((kb_dir / "doc-del-講義").iterdir()) == []
    assert _journal_is_empty()


# --- 刪除有頁次連結的項目(page-links D4)---


async def test_deleting_a_linked_pdf_unlinks_it_from_every_recording_first(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, clean_db: None
) -> None:
    from tests.unit.page_links_helpers import MINUS, PLUS, by_second, marks, pdf, recording

    first, second = await recording(client, tmp_path, "一"), await recording(client, tmp_path, "二")
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    body = await first.link(a, b)
    await second.link(a, b)
    await first.patch(by_second(body, 10)["id"], pdf_page=9)  # 指定過:只靠 CASCADE 會讓這列消失
    await first.patch(by_second(body, 40)["id"], document_id=b.item_id)
    assert (await client.delete(f"{ITEMS}{a.item_id}")).status_code == 204
    for rec, expected in ((first, [(40, 40, 37, b.item_id)]), (second, [])):
        assert marks(await rec.read()) == expected
    # 逐字稿更新後,原屬甲的句子仍不轉到乙(先證明真的重新解析過)
    await first.update([(10, "今天先看30頁的圖"), (20, "接著翻到31頁"), (40, "回家看40頁"), (50, "再看45頁")])
    assert [m[1] for m in marks(await first.read())] == [40, 45]


async def test_a_failed_pdf_delete_leaves_the_links(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.database import async_session_factory
    from tests.unit.page_links_helpers import PLUS, pdf, recording

    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    before = await rec.link(a)

    def locked(source: object, target: object) -> None:
        raise OSError("正在使用")

    with monkeypatch.context() as patched:
        patched.setattr("app.services.library.kb_files.os.rename", locked)
        assert (await client.delete(f"{ITEMS}{a.item_id}")).status_code == 409
    assert await rec.read() == before

    async def broken(self: object) -> None:
        raise OSError("提交失敗")

    with monkeypatch.context() as patched:
        patched.setattr(type(async_session_factory()), "commit", broken)
        with pytest.raises(OSError, match="提交失敗"):
            await client.delete(f"{ITEMS}{a.item_id}")
    assert await rec.read() == before
    assert a.path.is_file()


async def test_deleting_a_recording_leaves_the_pdf_its_offset_and_other_recordings(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, clean_db: None
) -> None:
    from tests.unit.page_links_helpers import PLUS, pdf, recording

    first, second = await recording(client, tmp_path, "一"), await recording(client, tmp_path, "二")
    a = await pdf(client, kb_dir, "甲", PLUS)
    await first.link(a)
    before = await second.link(a)
    assert (await client.delete(f"{ITEMS}{first.item_id}")).status_code == 204
    after = await second.read()
    assert after["marks"] == before["marks"]
    assert (after["documents"][0]["offset"], after["documents"][0]["other_recordings"]) == (2, 0)


async def test_deleting_waits_for_a_background_page_plan(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """升級前匯入的掃描檔在背景補建頁資料時被刪:刪除等它寫完,不可讓它寫到已不存在的項目。"""
    import asyncio

    from app.database import async_session_factory
    from app.services.documents.recognition import plan, store
    from app.services.index import segments
    from tests.unit.recognition_helpers import add_pdf, scanned_pdf

    stored = await add_pdf(kb_dir, scanned_pdf(2), "升級前", planned=False)
    real, entered, release = plan.apply_plan, asyncio.Event(), asyncio.Event()

    async def slow(*args: object) -> None:
        entered.set()
        await release.wait()
        await real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(plan, "apply_plan", slow)

    async def background() -> None:
        async with async_session_factory() as db:
            item = await db.get(Item, stored.item_id)
            assert item is not None
            await segments._plan_missing(db, item, stored.path)

    planning = asyncio.create_task(background())
    await asyncio.wait_for(entered.wait(), 30)
    deleting = asyncio.create_task(client.delete(f"{ITEMS}{stored.item_id}"))

    async def delete_has_arrived() -> None:
        """不是在等頁資料的鎖,就是(沒有鎖時)已經刪完。"""
        while not deleting.done() and not getattr(store.pages_lock(), "_waiters", None):
            await asyncio.sleep(0.005)

    await asyncio.wait_for(delete_has_arrived(), 30)
    release.set()
    await asyncio.wait_for(planning, 30)
    assert (await asyncio.wait_for(deleting, 30)).status_code == 204
