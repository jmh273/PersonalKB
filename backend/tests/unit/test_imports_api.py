import hashlib
import os
from datetime import datetime
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import ItemFile
from app.services.library import kb_files
from tests.unit.vt_fixture import aligned_cues, make_group, srt_bytes, txt_bytes

CATEGORIES = "/api/v1/categories/"
SCAN = "/api/v1/imports/scan"
IMPORT = "/api/v1/imports/"
ITEMS = "/api/v1/items/"
STAMP_NS = 1_700_000_000_000_000_000  # 固定的來源修改時間(奈秒)


async def _category(client: AsyncClient, name: str) -> int:
    response = await client.post(CATEGORIES, json={"name": name})
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def _scan(client: AsyncClient, folder: Path) -> dict[str, dict[str, object]]:
    response = await client.post(SCAN, json={"paths": [str(folder)]})
    assert response.status_code == 200, response.text
    return {group["prefix"]: group for group in response.json()["groups"]}


async def _import(client: AsyncClient, folder: Path, prefixes: list[str], category_id: int) -> list[dict[str, object]]:
    response = await client.post(
        IMPORT, json={"source_dir": str(folder), "prefixes": prefixes, "category_id": category_id}
    )
    assert response.status_code == 200, response.text
    return list(response.json())


async def _stored_hashes(item_id: int) -> dict[str, str]:
    async with async_session_factory() as session:
        rows = await session.execute(select(ItemFile).where(ItemFile.item_id == item_id))
        return {row.role: row.sha256 for row in rows.scalars()}


def _stamp(paths: dict[str, Path]) -> None:
    for path in paths.values():
        os.utime(path, ns=(STAMP_NS, STAMP_NS))


async def test_scan_reports_new_groups_and_the_reason_for_unavailable_ones(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    make_group(src, "scan-週會")
    (src / "scan-只有字.polished.txt").write_bytes(txt_bytes(["甲"]))
    groups = await _scan(client, src)
    assert groups["scan-週會"]["status"] == "new"
    assert groups["scan-週會"]["reason"] is None
    assert groups["scan-只有字"]["status"] == "unavailable"
    assert groups["scan-只有字"]["reason"] == "沒有 MP3"


async def test_import_three_groups_copies_bytes_hash_mtime_and_metadata(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    lines = ("你好", "世界")
    full = make_group(
        src, "imp-完整", lines=lines, cues=aligned_cues(lines),
        manifest={"started_at": "2026-11-30T14:05:09", "total_duration_s": 100.5},
    )  # fmt: skip
    plain = make_group(src, "imp-無字幕", lines=lines)
    mismatch = make_group(src, "imp-不對齊", lines=lines, cues=aligned_cues(("你好", "不同")))
    for paths in (full, plain, mismatch):
        _stamp(paths)
    wanted_plain_time = "2026-05-06T07:08:09"
    os.utime(plain["audio"], (datetime(2026, 5, 6, 7, 8, 9).timestamp(),) * 2)  # 無 manifest:用 MP3 的 mtime

    category_id = await _category(client, "imp-會議")
    results = await _import(client, src, ["imp-完整", "imp-無字幕", "imp-不對齊"], category_id)
    assert [r["error"] for r in results] == [None, None, None]
    assert [r["title"] for r in results] == ["imp-完整", "imp-無字幕", "imp-不對齊"]

    folder = kb_dir / "imp-會議"
    for role, suffix in (("audio", ".audio.mp3"), ("polished_srt", ".polished.srt"), ("polished_txt", ".polished.txt")):
        copied = folder / ("imp-完整" + suffix)
        assert copied.read_bytes() == full[role].read_bytes()
        assert copied.stat().st_mtime_ns == STAMP_NS
    assert sorted(p.name for p in folder.iterdir() if p.name.startswith("imp-無字幕")) == [
        "imp-無字幕.audio.mp3",
        "imp-無字幕.polished.txt",
    ]

    full_item = (await client.get(f"{ITEMS}{results[0]['item_id']}")).json()
    assert full_item["timed"] is True
    assert full_item["recorded_at"] == "2026-11-30T14:05:09"
    assert full_item["duration_s"] == 100.5
    assert full_item["kind"] == "recording"
    assert full_item["source_changed"] is False
    plain_item = (await client.get(f"{ITEMS}{results[1]['item_id']}")).json()
    assert plain_item["timed"] is False
    assert plain_item["recorded_at"] == wanted_plain_time
    assert plain_item["duration_s"] is None
    mismatch_item = (await client.get(f"{ITEMS}{results[2]['item_id']}")).json()
    assert mismatch_item["timed"] is False
    assert mismatch_item["duration_s"] == 1.8  # SRT 最後一句 1000 + 800 毫秒

    # 雜湊是複製進去那份位元組的 SHA-256(用 hashlib 對來源位元組手算,不呼叫被測函式)
    stored = await _stored_hashes(int(results[0]["item_id"]))  # type: ignore[call-overload]
    assert stored == {
        "audio": hashlib.sha256(full["audio"].read_bytes()).hexdigest(),
        "polished_srt": hashlib.sha256(full["polished_srt"].read_bytes()).hexdigest(),
        "polished_txt": hashlib.sha256(full["polished_txt"].read_bytes()).hexdigest(),
    }


async def test_title_conflict_in_the_target_category_gets_a_number(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    make_group(first, "dup-週會", lines=("甲",))
    make_group(second, "dup-週會", lines=("乙",))
    category_id = await _category(client, "dup-會議")
    await _import(client, first, ["dup-週會"], category_id)
    result = (await _import(client, second, ["dup-週會"], category_id))[0]
    assert result["error"] is None
    assert result["title"] == "dup-週會 (2)"
    names = sorted(p.name for p in (kb_dir / "dup-會議").iterdir())
    assert names == [
        "dup-週會 (2).audio.mp3",
        "dup-週會 (2).polished.txt",
        "dup-週會.audio.mp3",
        "dup-週會.polished.txt",
    ]
    assert (kb_dir / "dup-會議" / "dup-週會 (2).polished.txt").read_bytes() == txt_bytes(["乙"])


async def test_one_group_failing_to_copy_leaves_no_trace_and_the_others_import(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    for prefix in ("part-週會1", "part-週會2", "part-週會3"):
        make_group(src, prefix)
    category_id = await _category(client, "part-會議")
    real_copy = kb_files.copy_to_temp

    def flaky(source: Path, dst_temp: Path) -> kb_files.CopyResult:
        if source.name == "part-週會2.polished.txt":  # 第 2 組:MP3 已複製,TXT 複製時失敗
            raise OSError("磁碟已滿")
        return real_copy(source, dst_temp)

    monkeypatch.setattr(kb_files, "copy_to_temp", flaky)
    results = await _import(client, src, ["part-週會1", "part-週會2", "part-週會3"], category_id)
    assert results[0]["error"] is None and results[2]["error"] is None
    assert results[1]["item_id"] is None
    assert "磁碟已滿" in str(results[1]["error"])
    leftovers = [p.name for p in (kb_dir / "part-會議").iterdir() if p.name.startswith("part-週會2")]
    assert leftovers == []  # 含 .pkb-tmp
    listed = (await client.get(ITEMS, params={"category_id": category_id})).json()
    assert sorted(i["title"] for i in listed) == ["part-週會1", "part-週會3"]


async def test_unknown_category_is_404(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "x")
    response = await client.post(
        IMPORT, json={"source_dir": str(src), "prefixes": ["x"], "category_id": 999999}
    )
    assert response.status_code == 404


async def test_rescan_after_import_shows_imported(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    src = tmp_path / "src"
    make_group(src, "re-週會")
    category_id = await _category(client, "re-會議")
    result = (await _import(client, src, ["re-週會"], category_id))[0]
    groups = await _scan(client, src)
    assert groups["re-週會"]["status"] == "imported"
    assert groups["re-週會"]["item_id"] == result["item_id"]


async def test_scan_rejects_the_knowledge_base_itself(client: AsyncClient, kb_dir: Path) -> None:
    await _category(client, "self-會議")
    response = await client.post(SCAN, json={"paths": [str(kb_dir / "self-會議")]})
    assert response.status_code == 400
    assert "知識庫" in response.json()["detail"]


# --- 3.2 來源已更新與覆寫更新 ---


async def _imported_item(client: AsyncClient, tmp_path: Path, tag: str, *, with_srt: bool = True) -> tuple[Path, int, dict[str, Path]]:
    src = tmp_path / "src"
    lines = ("你好", "世界")
    paths = make_group(src, f"{tag}-週會", lines=lines, cues=aligned_cues(lines) if with_srt else None)
    category_id = await _category(client, f"{tag}-會議")
    result = (await _import(client, src, [f"{tag}-週會"], category_id))[0]
    assert result["error"] is None
    return src, int(result["item_id"]), paths  # type: ignore[call-overload]


async def test_changed_source_is_flagged_only_after_a_scan(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src, item_id, paths = await _imported_item(client, tmp_path, "upd1")
    original = paths["polished_txt"].read_bytes()
    paths["polished_txt"].write_bytes(original.replace("好".encode(), "壞".encode()))

    # 還沒讀取來源:不比對
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is False
    groups = await _scan(client, src)
    assert groups["upd1-週會"]["status"] == "source_updated"
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is True


async def test_update_overwrites_files_clears_the_flag_and_rescan_says_imported(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src, item_id, paths = await _imported_item(client, tmp_path, "upd2")
    new_txt = paths["polished_txt"].read_bytes().replace("好".encode(), "壞".encode())
    paths["polished_txt"].write_bytes(new_txt)
    await _scan(client, src)

    response = await client.post(f"{ITEMS}{item_id}/update-from-source")
    assert response.status_code == 200, response.text
    assert response.json()["source_changed"] is False
    assert (kb_dir / "upd2-會議" / "upd2-週會.polished.txt").read_bytes() == new_txt
    assert (await _scan(client, src))["upd2-週會"]["status"] == "imported"
    assert [p.name for p in (kb_dir / "upd2-會議").iterdir() if p.name.endswith((".pkb-bak", ".pkb-tmp"))] == []


async def test_update_after_the_source_lost_its_srt_removes_it_and_untimes_the_item(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src, item_id, paths = await _imported_item(client, tmp_path, "upd3")
    assert (await client.get(f"{ITEMS}{item_id}")).json()["timed"] is True
    paths["polished_srt"].unlink()
    await _scan(client, src)
    response = await client.post(f"{ITEMS}{item_id}/update-from-source")
    assert response.status_code == 200
    assert response.json()["timed"] is False
    folder = kb_dir / "upd3-會議"
    assert not (folder / "upd3-週會.polished.srt").exists()
    assert sorted(p.name for p in folder.iterdir()) == ["upd3-週會.audio.mp3", "upd3-週會.polished.txt"]


async def test_update_failing_on_the_second_rename_restores_everything(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src, item_id, paths = await _imported_item(client, tmp_path, "upd4")
    folder = kb_dir / "upd4-會議"
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    paths["polished_txt"].write_bytes(paths["polished_txt"].read_bytes().replace("好".encode(), "壞".encode()))
    await _scan(client, src)

    calls: list[int] = []
    real_rename = os.rename  # 先存起來:下面的補丁會把 os.rename 本身換掉

    def fail_second(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> None:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("檔案被占用")
        real_rename(a, b)

    with monkeypatch.context() as patch:
        patch.setattr("app.services.library.kb_files.os.rename", fail_second)
        response = await client.post(f"{ITEMS}{item_id}/update-from-source")
    assert response.status_code == 409
    assert "upd4-週會.polished.srt" in response.json()["detail"]  # 第 2 對 = 第 2 個角色(SRT)的備份
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    assert after == before
    assert (await client.get(f"{ITEMS}{item_id}")).json()["source_changed"] is True


async def test_scan_tells_whether_a_group_without_mp3_has_a_polished_txt(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "gtxt-只有字.polished.txt").write_bytes(txt_bytes(["甲"]))
    (src / "gtxt-只有字幕.polished.srt").write_bytes(srt_bytes([(0, 1000, "甲")]))
    groups = await _scan(client, src)
    assert groups["gtxt-只有字"]["reason"] == "沒有 MP3"
    assert groups["gtxt-只有字"]["has_polished_txt"] is True
    assert groups["gtxt-只有字幕"]["reason"] == "沒有 MP3"
    assert groups["gtxt-只有字幕"]["has_polished_txt"] is False


async def test_scan_takes_several_files_and_preselects_each_group_once(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    make_group(src, "multi-甲")
    make_group(src, "multi-乙")
    paths = [str(src / name) for name in ("multi-甲.audio.mp3", "multi-甲.polished.txt")]
    body = (await client.post(SCAN, json={"paths": paths})).json()
    assert (body["source_dir"], body["preselect"]) == (str(src), ["multi-甲"])
    assert [g["prefix"] for g in body["groups"]] == ["multi-乙", "multi-甲"]
    both = (await client.post(SCAN, json={"paths": [*paths, str(src / "multi-乙.audio.mp3")]})).json()
    assert both["preselect"] == ["multi-甲", "multi-乙"]
    folder = (await client.post(SCAN, json={"paths": [str(src)]})).json()
    assert folder["preselect"] == []


@pytest.mark.parametrize("body", [{"path": "D:\\a"}, {"paths": "D:\\a"}, {}])
async def test_scan_rejects_the_old_body(client: AsyncClient, body: dict[str, str]) -> None:
    assert (await client.post(SCAN, json=body)).status_code == 422


async def test_scan_rejects_an_unusable_selection_with_400(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    make_group(tmp_path / "一", "x")
    make_group(tmp_path / "二", "y")
    for paths, detail in (
        ([], "請填入來源資料夾或檔案的路徑"),
        ([str(tmp_path / "一" / "x.audio.mp3"), str(tmp_path / "二" / "y.audio.mp3")], "一次只能選同一個資料夾裡的檔案"),
        ([str(tmp_path / "一"), str(tmp_path / "二")], "一次只能選一個資料夾"),
    ):
        response = await client.post(SCAN, json={"paths": paths})
        assert (response.status_code, response.json()["detail"]) == (400, detail)

