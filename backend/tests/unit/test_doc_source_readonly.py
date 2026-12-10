"""文件來源只讀:讀取、匯入、更新、移動、刪除的全流程都不能改動來源資料夾(檔名、大小、mtime、內容)。"""

import os
from pathlib import Path

import pytest
from httpx import AsyncClient

from tests.unit.doc_helpers import ITEMS, LONG_TEXT, docx_bytes, import_docs, scan_docs, write_doc
from tests.unit.pdf_fixture import ascii_pdf
from tests.unit.vt_fixture import new_category, snapshot_folder


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def test_document_source_folder_is_unchanged_by_the_whole_flow(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "src"
    write_doc(src, "a.pdf", ascii_pdf([LONG_TEXT]))
    write_doc(src, "b.docx", docx_bytes(["預算下週審查"], heading="第二章"))
    write_doc(src, "c.txt", "甲\n\n乙\n".encode())
    md = write_doc(src, "d.md", "# 標題\n內文甲".encode())
    others_before = [row for row in snapshot_folder(src) if row[0] != "d.md"]
    cat_a = await new_category(client, "dro-A")
    cat_b = await new_category(client, "dro-B")

    await scan_docs(client, src)
    results = await import_docs(client, src, ["a.pdf", "b.docx", "c.txt", "d.md"], cat_a)
    assert all(r["error"] is None for r in results), results
    md_id = int(str([r for r in results if r["name"] == "d.md"][0]["item_id"]))

    # 使用者改了來源 .md:這是「來源自己的變動」,之後的快照以它為基準。
    md.write_bytes("# 標題\n內文乙".encode())
    baseline = snapshot_folder(src)

    assert (await scan_docs(client, src))["d.md"]["status"] == "source_updated"
    assert (await client.post(f"{ITEMS}{md_id}/update-from-source")).status_code == 200
    assert (await client.patch(f"{ITEMS}{md_id}", json={"category_id": cat_b})).status_code == 200
    assert (await client.delete(f"{ITEMS}{md_id}")).status_code == 204

    assert snapshot_folder(src) == baseline
    assert [row for row in snapshot_folder(src) if row[0] != "d.md"] == others_before  # 匯入沒動其他三個


async def test_the_snapshot_comparison_does_detect_a_touched_document_source(tmp_path: Path) -> None:
    # 對照:快照函式必須抓得到「來源被動過」,否則上面那條的綠燈什麼都沒證明。
    src = tmp_path / "src"
    path = write_doc(src, "ctl.md", "內文".encode())
    baseline = snapshot_folder(src)
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert snapshot_folder(src) != baseline
