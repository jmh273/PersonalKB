"""逐頁分流(pdf-ocr D2)與規則改版後的重判(D3)。"""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from app.database import async_session_factory
from app.models import Item
from app.services.documents import extract_pdf
from app.services.documents.model import ExtractError
from app.services.documents.recognition import plan, service
from app.services.index import doc_segmenter, segments
from tests.fakes.fake_ocr import FakeOcr, fake_pdf
from tests.unit.pdf_fixture import cjk_identity_pages_pdf
from tests.unit.recognition_helpers import add_pdf, document, mixed_pdf, rows, set_page
from tests.unit.scan_fixture import RawPage, TextPage, build_pdf

GOOD = "預算審查會議紀錄在週三舉行"
DEVANAGARI = "कखगघङचछजझञटठडढण"
# 只有向量描邊、pdfminer 看不到文字也看不到圖片的頁
STROKES = RawPage(b"4 w 100 100 m 400 500 l S")


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


def _shape(planned: plan.Plan) -> list[tuple[int, str, str]]:
    return [(p.pdf_page, p.source, p.status) for p in planned.pages]


async def test_only_pages_without_a_text_layer_are_pending() -> None:
    assert _shape(await plan.plan_pages(mixed_pdf())) == [
        (1, "text", "done"),
        (2, "text", "done"),
        (3, "ocr", "pending"),
        (4, "text", "done"),
        (5, "ocr", "pending"),
    ]


async def test_garbled_pages_are_pending() -> None:
    planned = await plan.plan_pages(cjk_identity_pages_pdf([GOOD, DEVANAGARI]))
    assert _shape(planned) == [(1, "text", "done"), (2, "ocr", "pending")]


async def test_a_truly_empty_page_is_blank_but_vector_strokes_are_not() -> None:
    planned = await plan.plan_pages(build_pdf([TextPage((GOOD,)), None, STROKES]))
    assert _shape(planned) == [(1, "text", "done"), (2, "blank", "done"), (3, "ocr", "pending")]


async def test_a_file_with_only_blank_pages_is_rejected() -> None:
    with pytest.raises(ExtractError) as caught:
        await plan.plan_pages(build_pdf([None, None]))
    assert caught.value.reason == "這份文件沒有文字"


async def test_apply_plan_records_the_file_the_rule_and_the_offset(kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, mixed_pdf())
    found = await document(stored.item_id)
    assert (found.page_count, found.plan_rule, found.content_sha256, found.page_offset) == (
        5,
        "pdf/3",
        "",
        None,
    )
    assert [r.text for r in await rows(stored.item_id)] == [None] * 5


async def _reclassify(item_id: int, data: bytes) -> None:
    async with async_session_factory() as db:
        await plan.reclassify(db, item_id, data)
        await db.commit()


async def test_a_new_rule_moves_unfinished_pages_but_keeps_results(
    kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = cjk_identity_pages_pdf([GOOD, GOOD, DEVANAGARI, DEVANAGARI])
    stored = await add_pdf(kb_dir, data)
    await set_page(stored.item_id, 4, status="done", text="辨識好的字")
    # 新規則:什麼都算正常 → 待辨識的第 3 頁改用文字層,已有結果的第 4 頁不動
    monkeypatch.setattr(extract_pdf, "classify_page", lambda text: "ok")
    monkeypatch.setattr(doc_segmenter, "PDF_SEGMENTER", "pdf/next")
    await _reclassify(stored.item_id, data)
    assert [(r.source, r.status, r.text) for r in await rows(stored.item_id)] == [
        ("text", "done", None),
        ("text", "done", None),
        ("text", "done", None),
        ("ocr", "done", "辨識好的字"),
    ]
    assert (await document(stored.item_id)).plan_rule == "pdf/next"


async def test_a_new_rule_that_calls_the_layer_garbled_queues_the_page(
    kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = cjk_identity_pages_pdf([GOOD, GOOD])
    stored = await add_pdf(kb_dir, data)
    await set_page(stored.item_id, 2, edited=True, text="我改過的")
    monkeypatch.setattr(extract_pdf, "classify_page", lambda text: "garbled")
    await _reclassify(stored.item_id, data)
    assert [(r.source, r.status, r.text) for r in await rows(stored.item_id)] == [
        ("ocr", "pending", None),
        ("text", "done", "我改過的"),
    ]


# --- 計畫算得慢:寫入前要重查 ---


async def _index_while_planning(
    monkeypatch: pytest.MonkeyPatch, item_id: int, meanwhile: Callable[[], Awaitable[object]]
) -> str:
    """索引工作替沒有頁資料的 PDF 建計畫;計畫算完、寫入之前做 `meanwhile`。"""
    real, hit, go = plan.plan_pages, asyncio.Event(), asyncio.Event()

    async def held(data: bytes) -> plan.Plan:
        planned = await real(data)
        if not hit.is_set():
            hit.set()
            await go.wait()
        return planned

    monkeypatch.setattr(plan, "plan_pages", held)

    async def index() -> str:
        async with async_session_factory() as db:
            return await segments.ensure_segments(db, item_id, verify_source=True)

    task = asyncio.create_task(index())
    await asyncio.wait_for(hit.wait(), 30)
    await meanwhile()
    go.set()
    return await asyncio.wait_for(task, 30)


async def test_an_edit_saved_while_the_index_job_plans_survives(
    clean_db: None, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeOcr(monkeypatch).uninstall()
    stored = await add_pdf(kb_dir, fake_pdf(2), planned=False)

    async def save() -> None:
        async with async_session_factory() as db:
            await service.save_page(db, stored.item_id, 1, "使用者的修正")

    await _index_while_planning(monkeypatch, stored.item_id, save)
    first = (await rows(stored.item_id))[0]
    assert (first.edited, first.text) == (True, "使用者的修正")


async def test_the_index_job_writes_no_plan_for_an_item_deleted_meanwhile(
    clean_db: None, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeOcr(monkeypatch).uninstall()
    stored = await add_pdf(kb_dir, fake_pdf(1), planned=False)

    async def delete() -> None:
        async with async_session_factory() as db:
            await db.delete(await db.get(Item, stored.item_id))
            await db.commit()

    assert await _index_while_planning(monkeypatch, stored.item_id, delete) == "missing_item"
    assert await rows(stored.item_id) == []


async def test_the_index_job_writes_no_plan_for_a_file_updated_meanwhile(
    clean_db: None, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeOcr(monkeypatch).uninstall()
    stored = await add_pdf(kb_dir, fake_pdf(1), planned=False)

    async def update() -> None:
        async with async_session_factory() as db:
            item = await db.get(Item, stored.item_id)
            assert item is not None
            item.files[0].sha256 = "0" * 64
            await db.commit()

    await _index_while_planning(monkeypatch, stored.item_id, update)
    assert await rows(stored.item_id) == []


async def test_the_index_job_records_the_hash_of_the_bytes_it_planned(
    clean_db: None, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeOcr(monkeypatch).uninstall()
    stored = await add_pdf(kb_dir, fake_pdf(1), planned=False)
    other = fake_pdf(2)
    stored.path.write_bytes(other)  # 磁碟上的檔和紀錄上的雜湊不同
    async with async_session_factory() as db:
        await segments.ensure_segments(db, stored.item_id, verify_source=True)
    found = await document(stored.item_id)
    assert (found.file_sha256, found.page_count) == (hashlib.sha256(other).hexdigest(), 2)


async def test_a_new_rule_does_not_apply_an_old_layer_to_a_replaced_file(kb_dir: Path) -> None:
    stored = await add_pdf(kb_dir, fake_pdf(1))
    before = [(r.source, r.status, r.revision) for r in await rows(stored.item_id)]
    other = build_pdf([TextPage(("預算審查會議紀錄在週三舉行",))])
    await _reclassify(stored.item_id, other)  # 讀到的位元組不是頁資料所屬的那個檔
    assert [(r.source, r.status, r.revision) for r in await rows(stored.item_id)] == before
