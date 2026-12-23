"""獨立驗證找到的缺陷與缺少的情境(page-links D4、D6、D7)。逐字稿全部自編;位移固定 +2 與 −3。"""

import asyncio
import os
import shutil
import sqlite3
from collections.abc import AsyncIterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.database import async_session_factory, enable_sqlite_foreign_keys, get_db
from app.main import app
from app.models import PageMark, RecordingDocRange
from app.services.documents import pdf_render
from app.services.documents.recognition import worker
from app.services.page_links import extract, service
from tests.fakes.fake_ocr import FakeOcr, box, page_spec
from tests.unit.doc_helpers import STAMP_NS
from tests.unit.page_links_helpers import (
    ITEMS,
    LINES,
    MINUS,
    PLUS,
    Recording,
    by_second,
    marks,
    pdf,
    recording,
    set_offset,
)
from tests.unit.recognition_helpers import add_pdf, mixed_pdf
from tests.unit.scan_fixture import build_pdf
from tests.unit.vt_fixture import new_category

pytestmark = pytest.mark.usefixtures("clean_db")

SAME = "再看一次31頁這張圖"
ONCE = "中間隨便講一句話"
REP = ((10, SAME), (30, ONCE), (60, SAME), (80, "最後看40頁"))
CHANGED = (REP[0], REP[1], (60, "這裡整句換成別的內容"), REP[3])


def _pages(body: dict[str, Any]) -> list[tuple[int, int, str | None]]:
    return [(m["start_ms"] // 1000, m["pdf_page"], m["check_reason"]) for m in body["marks"]]


def _by_page(body: dict[str, Any]) -> dict[int, tuple[int, str | None]]:
    return {m["pdf_page"]: (m["start_ms"] // 1000, m["check_reason"]) for m in body["marks"]}


async def _linked(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, lines: Sequence[tuple[int, str]]
) -> tuple[Recording, dict[str, Any]]:
    rec = await recording(client, tmp_path, lines=lines)
    return rec, await rec.link(await pdf(client, kb_dir, "甲", PLUS))


# --- 重複句減少時,使用者的修改不可跳到別句 ---


async def test_a_chosen_page_on_a_rewritten_repeat_stays_there(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, body = await _linked(client, kb_dir, tmp_path, REP)
    await rec.patch(by_second(body, 60)["id"], pdf_page=5)
    await rec.update(CHANGED)
    assert _pages(await rec.read()) == [(10, 33, None), (60, 5, "cue_changed"), (80, 42, None)]


async def test_a_deleted_repeat_does_not_take_the_other_one(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, body = await _linked(client, kb_dir, tmp_path, REP)
    await rec.delete(by_second(body, 60)["id"])
    await rec.update(CHANGED)
    assert _pages(await rec.read()) == [(10, 33, None), (80, 42, None)]


async def test_a_manual_page_and_a_range_on_a_rewritten_repeat_stay_there(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path, lines=REP)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    await rec.link(a, b)
    await rec.add(2, 60, a, 7)
    await rec.range_from(2, 60, b)
    await rec.update(CHANGED)
    body = await rec.read()
    assert [(m["start_ms"] // 1000, m["origin"]) for m in body["marks"] if m["pdf_page"] == 7] == [(60, "manual")]
    assert [r["from_ms"] for r in body["ranges"]] == [60000]


@pytest.mark.parametrize("kept", [10, 60])
async def test_two_repeats_reduced_to_one_while_everything_shifts(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, kept: int
) -> None:
    rec, body = await _linked(client, kb_dir, tmp_path, REP)
    await rec.patch(by_second(body, 10)["id"], pdf_page=5)
    await rec.patch(by_second(body, 60)["id"], pdf_page=6)
    await rec.update([(s + 200, t) for s, t in REP if t != SAME or s == kept])
    pages = {10: 5, 60: 6}
    gone = 70 - kept
    assert _by_page(await rec.read()) == {
        pages[kept]: (kept + 200, None), pages[gone]: (gone + 200, "cue_missing"), 42: (280, None)
    }  # fmt: skip


@pytest.mark.parametrize("removed", [10, 50, 60])
async def test_three_repeats_reduced_to_two_then_one(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, removed: int
) -> None:
    lines = ((10, SAME), (30, "最後看40頁"), (50, SAME), (60, SAME))  # 40 頁那句是平移的錨點
    rec, body = await _linked(client, kb_dir, tmp_path, lines)
    pages = {10: 5, 50: 6, 60: 7}
    for second, page in pages.items():
        await rec.patch(by_second(body, second)["id"], pdf_page=page)
    left = [(s + 200, t) for s, t in lines if s != removed]
    await rec.update(left)
    assert _by_page(await rec.read()) == {
        42: (230, None), **{page: (s + 200, "cue_missing" if s == removed else None) for s, page in pages.items()}
    }
    again = max(s for s in pages if s != removed)
    survivor = min(s for s in pages if s != removed)
    await rec.update([(s, t) for s, t in left if s != again + 200])
    got = _by_page(await rec.read())
    assert got[pages[survivor]] == (survivor + 200, None)
    assert got[pages[again]] == (again + 200, "cue_missing")


async def test_untouched_repeats_keep_following_the_sentences(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, _body = await _linked(client, kb_dir, tmp_path, REP)
    await rec.update([(s + 200, t) for s, t in REP if s != 10])
    assert _pages(await rec.read()) == [(260, 33, None), (280, 42, None)]


async def test_the_repeat_count_is_refreshed_after_each_matching(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec, body = await _linked(client, kb_dir, tmp_path, [(10, SAME), (30, ONCE)])
    await rec.patch(by_second(body, 10)["id"], pdf_page=5)
    await rec.update([(10, SAME), (30, ONCE), (60, SAME)])
    await rec.read()  # 解析是讀取時才做
    await rec.update([(10, "這裡整句換成別的內容"), (30, ONCE), (60, SAME)])
    assert _pages(await rec.read()) == [(10, 5, "cue_changed"), (60, 33, None)]


# --- 解除後新講義接手 ---


async def test_an_adopted_mark_whose_line_vanished_is_flagged_missing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    b = await pdf(client, kb_dir, "乙", MINUS)
    c = await pdf(client, kb_dir, "丙", PLUS)
    await rec.link(a, b)
    await rec.unlink(a)
    await rec.update([LINES[0], LINES[2], LINES[3]])  # 「接著翻到31頁」那句沒了
    await rec.read()
    got = {m["cue_text"]: (m["cue_index"], m["check_reason"]) for m in (await rec.link(c))["marks"]}
    assert got[LINES[1][1]] == (None, "cue_missing")
    assert got[LINES[0][1]] == (0, None)


# --- 連結的回應就要說得出辨識中 ---


@pytest.mark.parametrize("component", [True, False])
async def test_linking_an_unplanned_pdf_reports_recognizing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, component: bool
) -> None:
    fake = FakeOcr(monkeypatch)
    if not component:
        fake.uninstall()
    gates = [fake.stall(n) for n in range(1, 10)]
    rec = await recording(client, tmp_path)
    stored = await add_pdf(kb_dir, mixed_pdf(), "升級前", planned=False)
    try:
        assert (await rec.link(stored))["documents"][0]["recognizing"] is component
    finally:
        await worker.stop()
        for gate in gates:
            gate.set()


# --- 抽取規則改版 ---


async def test_a_rule_change_drops_untouched_hits_and_keeps_the_users(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [(10, "這本總共71頁"), (20, "看31頁"), (30, "總共還有51頁")]
    rec, body = await _linked(client, kb_dir, tmp_path, lines)
    await rec.patch(by_second(body, 30)["id"], pdf_page=5)
    real = extract.extract_pages
    monkeypatch.setattr(service, "EXTRACT_RULE", "pages/next")
    monkeypatch.setattr(
        service, "extract_pages", lambda t: extract.Extraction([], False) if "總共" in t else real(t)
    )
    assert _pages(await rec.read()) == [(20, 33, None), (30, 5, "cue_changed")]
    await rec.patch(by_second(await rec.read(), 30)["id"], confirmed=True)
    await rec.update([*lines, (90, "下週見")])
    assert _pages(await rec.read()) == [(20, 33, None), (30, 5, None)]


# --- cue_missing ---


async def test_a_line_that_comes_back_is_no_longer_missing(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    await rec.add(2, 30, a, 7)
    await rec.range_from(2, 30, a)
    await rec.update([LINES[0], LINES[1], LINES[3]])
    assert by_second(await rec.read(), 30)["check_reason"] == "cue_missing"
    await rec.update(LINES)
    body = await rec.read()
    assert (by_second(body, 30)["cue_index"], by_second(body, 30)["check_reason"]) == (2, None)
    assert body["ranges"][0]["check_reason"] is None


async def test_a_confirmed_missing_line_is_not_flagged_again(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    await rec.add(2, 30, a, 7)
    base = [LINES[0], LINES[1], LINES[3]]
    await rec.update(base)
    await rec.patch(by_second(await rec.read(), 30)["id"], confirmed=True)
    await rec.update([*base, (90, "最後看45頁")])
    assert by_second(await rec.read(), 30)["check_reason"] is None


async def test_a_range_follows_the_missing_line_rules_of_a_mark(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    made = (await rec.range_from(2, 30, a))["ranges"][0]

    async def shown() -> tuple[int, str | None, int | None]:
        found = (await rec.read())["ranges"][0]
        async with async_session_factory() as db:
            row = await db.get(RecordingDocRange, found["id"])
            assert row is not None
            return found["from_ms"] // 1000, found["check_reason"], row.cue_index

    assert await shown() == (30, None, 2)
    base = [LINES[0], LINES[1], LINES[3]]
    await rec.update(base)
    assert await shown() == (30, "cue_missing", None)
    confirmed = await client.patch(f"{rec.url}/ranges/{made['id']}", json={"confirmed": True})
    assert confirmed.status_code == 200, confirmed.text
    await rec.update([*base, (90, "最後看45頁")])
    assert await shown() == (30, None, None)
    await rec.update(base)
    assert await shown() == (30, None, None)
    await rec.update([LINES[0], LINES[1], (33, LINES[2][1]), LINES[3]])
    assert await shown() == (33, None, 2)


async def test_a_range_that_comes_back_unconfirmed_drops_the_missing_flag(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    await rec.link(a)
    await rec.range_from(2, 30, a)
    await rec.update([LINES[0], LINES[1], LINES[3]])
    assert (await rec.read())["ranges"][0]["check_reason"] == "cue_missing"
    await rec.update([LINES[0], LINES[1], (33, LINES[2][1]), LINES[3]])
    found = (await rec.read())["ranges"][0]
    assert (found["from_ms"], found["check_reason"]) == (33000, None)


# --- 使用者改過就是看過了 ---


@pytest.mark.parametrize("reason", ["corrected", "cue_changed", "cue_missing", "doc_changed"])
async def test_changing_the_page_or_document_clears_the_flag(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, reason: str
) -> None:
    rec = await recording(client, tmp_path)
    a, b = await pdf(client, kb_dir, "甲", PLUS), await pdf(client, kb_dir, "乙", MINUS)
    mark = (await rec.link(a, b))["marks"][0]

    async def flag() -> None:
        async with async_session_factory() as db:
            row = await db.get(PageMark, mark["id"])
            assert row is not None
            row.check_reason = reason
            await db.commit()

    async def shown() -> str | None:
        return str((await rec.read())["marks"][0]["check_reason"])

    await flag()
    await rec.patch(mark["id"], pdf_page=mark["pdf_page"], document_id=a.item_id)  # 值沒變
    assert await shown() == reason
    refused = await client.patch(f"{rec.url}/marks/{mark['id']}", json={"pdf_page": 999})
    assert (refused.status_code, await shown()) == (422, reason)
    assert (await rec.patch(mark["id"], pdf_page=mark["pdf_page"] + 1))["marks"][0]["check_reason"] is None
    await flag()
    assert (await rec.patch(mark["id"], document_id=b.item_id))["marks"][0]["check_reason"] is None


# --- 更新 PDF:原本就超出範圍的不標 ---


@pytest.mark.parametrize(("offset", "outside"), [(PLUS, 85), (MINUS, 2)])
async def test_an_update_flags_only_pages_that_were_in_range_before(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, offset: int, outside: int
) -> None:
    from tests.unit.test_page_links_pdf_update import ORIGINAL, _imported

    case = await _imported(client, kb_dir, tmp_path, ORIGINAL)
    await set_offset(client, case.document, offset)
    rec = await recording(client, tmp_path, lines=[(10, f"看{outside}頁"), (20, "看10頁")])
    await rec.link(case.document)
    replaced = [*ORIGINAL]
    replaced[10 + offset - 1] = "gone"
    await case.apply(["new", *replaced])
    body = await rec.read()
    assert by_second(body, 10)["check_reason"] is None
    assert by_second(body, 20)["check_reason"] == "doc_changed"


async def test_a_chosen_page_left_out_of_range_is_not_flagged_by_the_next_update(
    client: AsyncClient, kb_dir: Path, tmp_path: Path
) -> None:
    from tests.unit.test_page_links_pdf_update import ORIGINAL, _setup

    case, rec = await _setup(client, kb_dir, tmp_path)
    await case.apply(ORIGINAL[:15])  # 指定在第 20 頁的那張沒了
    got = by_second(await rec.read(), 20)
    assert (got["out_of_range"], got["check_reason"]) == (True, "doc_changed")
    await rec.patch(got["id"], confirmed=True)
    case.change(["new", *ORIGINAL[:15]])
    os.utime(case.source, ns=(STAMP_NS + 2_000_000_000, STAMP_NS + 2_000_000_000))
    assert (await case.update()).status_code == 200
    assert by_second(await rec.read(), 20)["check_reason"] is None


# --- 先前沒有自動測試的情境 ---


async def test_the_offset_found_by_recognition_converts_automatic_pages_only(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeOcr(monkeypatch)
    stored = await add_pdf(kb_dir, build_pdf([page_spec(n) for n in range(1, 7)]))
    for pdf_page in (3, 4, 5, 6):
        width, height = (await pdf_render.render_page(stored.data, pdf_page, pdf_render.OCR_DPI, 0)).size
        number = str(pdf_page - PLUS)
        fake.boxes[(pdf_page, 0)] = [box(number, width / 2 - 10, height * 0.97 - 12, 20, 24)]
    rec = await recording(client, tmp_path, lines=[(10, "看1頁"), (20, "看2頁")])
    body = await rec.link(stored)
    assert [m["pdf_page"] for m in body["marks"]] == [1, 2]
    await rec.add(1, 20, stored, 5)
    worker.enqueue(stored.item_id)
    await asyncio.wait_for(worker.wait_idle(), 30)
    body = await rec.read()
    assert body["documents"][0]["offset"] == PLUS
    assert [(m["origin"], m["pdf_page"]) for m in body["marks"]] == [("auto", 3), ("auto", 4), ("manual", 5)]


async def test_moving_categories_keeps_the_links(client: AsyncClient, kb_dir: Path, tmp_path: Path) -> None:
    rec = await recording(client, tmp_path)
    a = await pdf(client, kb_dir, "甲", PLUS)
    before = await rec.link(a)
    category = await new_category(client, "別處")
    for item_id in (a.item_id, rec.item_id):
        response = await client.patch(f"{ITEMS}{item_id}", json={"category_id": category})
        assert response.status_code == 200, response.text
        assert await rec.read() == before


async def test_copying_only_the_database_and_the_library_keeps_the_links(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = await recording(client, tmp_path)
    before = await rec.link(await pdf(client, kb_dir, "甲", PLUS))
    copy = tmp_path / "moved.db"
    original = settings.DATABASE_URL.split("///", 1)[1]
    with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(copy)) as target:
        source.backup(target)
    with closing(sqlite3.connect(original)) as source:  # 原庫清掉:讀到的只能來自複本
        source.execute("DELETE FROM page_marks")
        source.commit()
    shutil.copytree(kb_dir, tmp_path / "moved-kb")
    shutil.rmtree(kb_dir)
    shutil.rmtree(tmp_path / "src-課")
    monkeypatch.setattr(settings, "KB_DIR", str(tmp_path / "moved-kb"))
    engine = create_async_engine("sqlite+aiosqlite:///" + copy.as_posix())
    enable_sqlite_foreign_keys(engine.sync_engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def moved_db() -> AsyncIterator[AsyncSession]:
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, moved_db)
    try:
        assert await rec.read() == before
        assert marks(before)
    finally:
        await engine.dispose()
