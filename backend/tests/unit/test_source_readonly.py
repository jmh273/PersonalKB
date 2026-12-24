"""來源只讀:讀取、匯入、更新、移動、刪除的全流程都不能改動來源資料夾(檔名、大小、mtime、內容)。"""

import os
from pathlib import Path

from httpx import AsyncClient

from tests.unit.vt_fixture import aligned_cues, make_group, new_category, snapshot_folder

LINES = ("你好", "世界")


async def test_source_folder_is_unchanged_by_the_whole_flow(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    paths = make_group(
        src, "ro-週會", lines=LINES, cues=aligned_cues(LINES),
        manifest={"started_at": "2026-11-30T14:05:09", "total_duration_s": 2.0},
    )  # fmt: skip
    cat_a = await new_category(client, "ro-A")
    cat_b = await new_category(client, "ro-B")

    scanned = await client.post("/api/v1/imports/scan", json={"paths": [str(src)]})
    assert scanned.status_code == 200
    imported = await client.post(
        "/api/v1/imports/", json={"source_dir": str(src), "prefixes": ["ro-週會"], "category_id": cat_a}
    )
    assert imported.json()[0]["error"] is None
    item_id = imported.json()[0]["item_id"]

    # 使用者重新潤稿:這是「來源自己的變動」,之後的快照以它為基準。
    paths["polished_txt"].write_bytes(paths["polished_txt"].read_bytes().replace("好".encode(), "壞".encode()))
    baseline = snapshot_folder(src)

    again = await client.post("/api/v1/imports/scan", json={"paths": [str(src)]})
    assert again.json()["groups"][0]["status"] == "source_updated"
    assert (await client.post(f"/api/v1/items/{item_id}/update-from-source")).status_code == 200
    assert (await client.patch(f"/api/v1/items/{item_id}", json={"category_id": cat_b})).status_code == 200
    assert (await client.delete(f"/api/v1/items/{item_id}")).status_code == 204

    assert snapshot_folder(src) == baseline


async def test_the_snapshot_comparison_does_detect_a_touched_source(tmp_path: Path) -> None:
    # 對照:快照函式必須抓得到「來源被動過」,否則上面那條的綠燈什麼都沒證明。
    src = tmp_path / "src"
    paths = make_group(src, "ctl-週會", lines=LINES)
    baseline = snapshot_folder(src)

    stat = paths["audio"].stat()
    os.utime(paths["audio"], ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert snapshot_folder(src) != baseline  # 只動 mtime

    paths["audio"].write_bytes(paths["audio"].read_bytes())  # 內容相同(mtime 又變了)
    paths["polished_txt"].write_bytes(paths["polished_txt"].read_bytes() + b"x")
    assert snapshot_folder(src) != baseline  # 內容與大小

    (src / "ctl-新檔.txt").write_bytes(b"x")
    assert [row[0] for row in snapshot_folder(src)].count("ctl-新檔.txt") == 1  # 多出來的檔也看得到
