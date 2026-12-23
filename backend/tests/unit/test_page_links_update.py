"""逐字稿更新後人工修改都保留(page-links D6):走端點。"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from tests.unit.page_links_helpers import (
    LINES,
    PLUS,
    Recording,
    by_second,
    marks,
    pdf,
    recording,
)
from tests.unit.recognition_helpers import Stored

pytestmark = pytest.mark.usefixtures("clean_db")

MARKER = (90, "最後看45頁")  # 出現在結果裡 = 真的重新解析過


async def _linked(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, lines: Sequence[tuple[int, str]] = LINES
) -> tuple[Recording, Stored, dict[str, Any]]:
    rec = await recording(client, tmp_path, lines=lines)
    a = await pdf(client, kb_dir, "甲", PLUS)
    return rec, a, await rec.link(a)


async def _reparsed(rec: Recording, lines: Sequence[tuple[int, str]]) -> list[tuple[int, int, str | None]]:
    """更新逐字稿後再讀;回傳 (秒, PDF 頁, 待確認原因),不含確認有重新解析的那一筆。"""
    await rec.update([*lines, MARKER])
    body = await rec.read()
    assert by_second(body, MARKER[0])["printed_page"] == 45
    return [(m["start_ms"] // 1000, m["pdf_page"], m["check_reason"]) for m in body["marks"][:-1]]


async def test_edits_and_deletions_survive_other_lines_changing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, _a, body = await _linked(client, kb_dir, tmp_path)
    await rec.patch(by_second(body, 10)["id"], pdf_page=45)
    await rec.delete(by_second(body, 20)["id"])
    changed = [LINES[0], LINES[1], (30, "下課前先整理今天的重點"), LINES[3]]
    assert await _reparsed(rec, changed) == [(10, 45, None), (40, 42, None)]


async def test_everything_follows_a_shift_including_manual_marks_and_ranges(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, a, body = await _linked(client, kb_dir, tmp_path)
    b = await pdf(client, kb_dir, "乙", -3)
    await rec.link(b)
    await rec.patch(by_second(body, 10)["id"], pdf_page=45)
    assert (await rec.add(2, 30, a, 7)).status_code == 200
    await rec.range_from(3, 40, b)
    later = [(second + 12, text) for second, text in LINES]
    await rec.update([*later, (102, "最後看45頁")])
    body = await rec.read()
    assert marks(body) == [
        (22, 43, 45, a.item_id),
        (32, 31, 33, a.item_id),
        (42, 5, 7, a.item_id),
        (52, 40, 37, b.item_id),
        (102, 45, 42, b.item_id),  # 分界後多出的一句屬於乙
    ]
    assert [(r["from_ms"], r["check_reason"]) for r in body["ranges"]] == [(52000, None)]


async def test_only_the_second_of_three_identical_lines_keeps_the_edit(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    lines = [(10, "再看31頁"), (30, "再看31頁"), (50, "再看31頁")]
    rec, _a, body = await _linked(client, kb_dir, tmp_path, lines)
    await rec.patch(by_second(body, 30)["id"], pdf_page=45)
    later = [(second + 12, text) for second, text in lines]
    assert await _reparsed(rec, later) == [(22, 33, None), (42, 45, None), (62, 33, None)]


async def test_a_chosen_page_stays_when_the_line_says_another_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, _a, body = await _linked(client, kb_dir, tmp_path, [(10, "看30頁")])
    await rec.patch(by_second(body, 10)["id"], pdf_page=34)
    assert await _reparsed(rec, [(10, "看35頁")]) == [(10, 34, "cue_changed")]


async def test_a_deleted_mark_whose_line_says_another_page(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, _a, body = await _linked(client, kb_dir, tmp_path, [(10, "看30頁")])
    await rec.delete(by_second(body, 10)["id"])
    assert await _reparsed(rec, [(10, "看35頁")]) == [(10, 37, None)]


async def test_a_vanished_line_keeps_the_manual_mark(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    rec, a, _body = await _linked(client, kb_dir, tmp_path)
    assert (await rec.add(2, 30, a, 7)).status_code == 200
    changed = [LINES[0], LINES[1], LINES[3]]
    assert await _reparsed(rec, changed) == [(10, 32, None), (20, 33, None), (30, 7, "cue_missing"), (40, 42, None)]
    body = await rec.read()
    assert by_second(body, 30)["cue_index"] is None


async def test_an_update_without_srt_keeps_everything_until_one_returns(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, _a, body = await _linked(client, kb_dir, tmp_path)
    await rec.patch(by_second(body, 10)["id"], pdf_page=45)
    before = await rec.read()
    await rec.update(None)
    assert await rec.read() == before
    assert await _reparsed(rec, LINES) == [(10, 45, None), (20, 33, None), (40, 42, None)]
