"""問答 API(假傳輸層,不打真 API):分類過濾、出處驗證、找不到、錯誤對應、費用。

資料:週會(會議,有時間對應,一句 75500–80000 毫秒「預算審查在週三」)、月會(講座,沒有時間對應,
「預算審查在週五」)、閒聊(會議,沒有時間對應,「天氣很好」)各一段 → 依據帳最多 3 段。
"""

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database import async_session_factory
from app.models import LlmUsage
from app.services.documents.recognition import worker
from app.services.index import jobs
from app.services.index import segments as segments_service
from tests.fakes.fake_ocr import FakeOcr, page_spec
from tests.fakes.fake_transport import FakeApiError, FakeTransport, keyword_vector
from tests.unit.recognition_helpers import TEXT_1, TEXT_2, TEXT_4, add_pdf, scanned_pdf
from tests.unit.scan_fixture import build_pdf
from tests.unit.vt_fixture import import_prefix, make_group, new_category

pytestmark = pytest.mark.usefixtures("real_index_jobs")

KEY = "k" * 35 + "WXYZ"
ANSWER_USAGE = (1000, 200, 300)  # → 答案費用 (1000×1.5 + 500×9)/1e6 = 0.006
EMBED_TOKENS = 10  # → 問題向量費用 10×0.20/1e6 = 0.000002


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


class World:
    def __init__(self, client: AsyncClient, kb_dir: Path, tmp_path: Path, transport: FakeTransport) -> None:
        self.client, self.kb_dir, self.tmp_path, self.transport = client, kb_dir, tmp_path, transport
        self.ids: dict[str, int] = {}
        self.categories: dict[str, int] = {}

    async def item(self, category: str, title: str, line: str, cue: tuple[int, int] | None) -> None:
        if category not in self.categories:
            self.categories[category] = await new_category(self.client, category)
        folder = self.tmp_path / "src"
        cues = None if cue is None else [(cue[0], cue[1], line)]
        make_group(folder, title, lines=[line], cues=cues)
        self.ids[title] = await import_prefix(self.client, folder, title, self.categories[category])

    async def build_index(self) -> None:
        jobs.kick(list(self.ids.values()))
        await jobs.wait_idle()
        self.transport.embed_calls.clear()
        self.transport.count_calls.clear()

    async def ask(self, question: str = "預算審查何時舉行", category_ids: list[int] | None = None) -> httpx.Response:
        return await self.client.post("/api/v1/ask/", json={"question": question, "category_ids": category_ids})


@pytest.fixture
async def world(client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport) -> World:
    from app.llm.transport import TransportUsage

    fake_transport.vector_fn = keyword_vector(["預算審查", "天氣"])
    fake_transport.embed_input_tokens = EMBED_TOKENS
    fake_transport.usage = TransportUsage(*ANSWER_USAGE)
    result = World(client, kb_dir, tmp_path, fake_transport)
    await client.put("/api/v1/settings/key", json={"key": KEY})  # 匯入會自動 kick,先有金鑰
    await result.item("會議", "週會", "預算審查在週三", (75500, 80000))
    await result.item("講座", "月會", "預算審查在週五", None)
    await result.item("會議", "閒聊", "天氣很好", None)
    await result.build_index()
    return result


def answer_with(text: str, found: bool = True) -> str:
    return json.dumps({"found": found, "answer": text}, ensure_ascii=False)


def ledger_titles(prompt: str) -> dict[int, str]:
    """從送給 Gemini 的提示解出 代號 → 項目標題。"""
    return {int(n): title for n, title in re.findall(r"\[S(\d+)\] 項目:(.*?)\|", prompt)}


async def usage_rows() -> list[LlmUsage]:
    async with async_session_factory() as db:
        return list((await db.execute(select(LlmUsage).order_by(LlmUsage.id))).scalars())


async def test_category_filter_happens_before_ranking(world: World) -> None:
    world.transport.text = answer_with("預算審查在週三[S1]")
    body = (await world.ask("預算審查", [world.categories["會議"]])).json()
    prompt = world.transport.generate_calls[-1]["prompt"]
    assert "週三" in prompt and "週五" not in prompt
    assert "分類:會議" in prompt and "分類:講座" not in prompt
    assert body["status"] == "answered"
    assert {s["item_id"] for s in body["sources"]} <= {world.ids["週會"], world.ids["閒聊"]}


async def test_all_categories_control_sees_both_categories(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    assert (await world.ask("預算審查", None)).status_code == 200
    prompt = world.transport.generate_calls[-1]["prompt"]
    assert "週三" in prompt and "週五" in prompt


async def test_a_code_outside_the_ledger_is_blocked_with_cost_and_usage(world: World) -> None:
    world.transport.text = answer_with("週三審查[S4]")
    response = await world.ask("預算審查")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "blocked" and body["answer"] is None and body["sources"] == []
    assert "S4" in body["reason"]
    assert body["cost_usd"] == pytest.approx(0.006 + 0.000002)
    purposes = [r.purpose for r in await usage_rows()][-2:]
    assert purposes == ["query_embedding", "answer"]


async def test_not_found_has_no_answer_and_no_sources(world: World) -> None:
    world.transport.text = answer_with("瞎掰[S9]", found=False)
    body = (await world.ask()).json()
    assert body["status"] == "not_found" and body["answer"] is None and body["sources"] == []


async def test_answered_sources_are_the_cited_ones_in_first_appearance_order(world: World) -> None:
    def handler(call: dict[str, Any]) -> str:
        titles = ledger_titles(call["prompt"])
        assert len(titles) == 3
        return answer_with("[S3]甲[S1]乙[S3]")

    world.transport.generate_handler = handler
    body = (await world.ask("預算審查")).json()
    prompt_titles = ledger_titles(world.transport.generate_calls[-1]["prompt"])
    assert body["status"] == "answered"
    assert [s["code"] for s in body["sources"]] == [3, 1]
    assert [s["title"] for s in body["sources"]] == [prompt_titles[3], prompt_titles[1]]
    assert body["answer"] == "[S3]甲[S1]乙[S3]"


async def test_timed_source_carries_the_first_sentence_start(world: World) -> None:
    world.transport.text = answer_with("[S1][S2][S3]")
    sources = (await world.ask("預算審查")).json()["sources"]
    by_title = {s["title"]: s for s in sources}
    meeting = by_title["週會"]
    assert (meeting["timed"], meeting["start_ms"], meeting["end_ms"]) == (True, 75500, 80000)
    assert meeting["item_id"] == world.ids["週會"] and meeting["category_name"] == "會議"
    assert meeting["excerpt"] == "預算審查在週三"
    for title in ("月會", "閒聊"):
        assert (by_title[title]["timed"], by_title[title]["start_ms"], by_title[title]["end_ms"]) == (False, None, None)


async def test_a_stale_item_in_scope_is_counted_as_excluded(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as quiet:
        quiet.setattr(jobs, "kick", lambda item_ids: None)
        moved = await world.client.patch(
            f"/api/v1/items/{world.ids['閒聊']}", json={"category_id": world.categories["講座"]}
        )
        assert moved.status_code == 200
    world.transport.text = answer_with("預算審查[S1]")
    body = (await world.ask("預算審查")).json()
    assert body["excluded_items"] == 1
    assert "天氣很好" not in world.transport.generate_calls[-1]["prompt"]


async def test_changed_embedding_model_blocks_asking_without_any_gemini_call(world: World) -> None:
    await world.client.patch("/api/v1/settings/", json={"embedding_model": "other-embedding"})
    response = await world.ask()
    assert response.status_code == 409
    assert "索引過期" in response.json()["detail"]
    assert world.transport.generate_calls == [] and world.transport.embed_calls == []


async def test_a_category_without_items_has_no_data(world: World) -> None:
    empty = await new_category(world.client, "空的")
    response = await world.ask("預算審查", [empty])
    assert response.status_code == 409 and "沒有資料" in response.json()["detail"]
    assert world.transport.generate_calls == []


async def test_missing_index_with_a_key_says_not_built_yet(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    world = World(client, kb_dir, tmp_path, fake_transport)
    with monkeypatch.context() as quiet:  # 有金鑰但沒有算過索引:匯入不自動補算
        quiet.setattr(jobs, "kick", lambda item_ids: None)
        await world.item("會議", "週會", "預算審查在週三", None)
    response = await world.ask()
    assert response.status_code == 409 and "尚未建立索引" in response.json()["detail"]
    assert fake_transport.total_calls == 0


async def test_never_set_key_with_an_item_reports_the_key_reason_not_the_index(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport
) -> None:
    world = World(client, kb_dir, tmp_path, fake_transport)
    await world.item("會議", "週會", "預算審查在週三", None)
    jobs.kick([world.ids["週會"]])  # 沒有金鑰:索引失敗、向量檔不存在
    await jobs.wait_idle()
    response = await world.ask()
    assert response.status_code == 409
    assert "尚未設定 Gemini 金鑰" in response.json()["detail"]
    assert "尚未建立索引" not in response.json()["detail"]
    assert fake_transport.total_calls == 0


async def test_no_key_is_reported_as_such(world: World) -> None:
    await world.client.delete("/api/v1/settings/key")
    response = await world.ask()
    assert response.status_code == 409
    assert "尚未設定" in response.json()["detail"]
    assert world.transport.generate_calls == []


async def test_quota_and_network_errors_map_to_their_statuses(world: World) -> None:
    world.transport.generate_error = FakeApiError(429)
    quota = await world.ask()
    assert quota.status_code == 429 and "額度" in quota.json()["detail"]
    world.transport.generate_error = httpx.ConnectError("x")
    network = await world.ask()
    assert network.status_code == 503 and "連不上" in network.json()["detail"]


async def test_bad_json_from_gemini_is_a_502(world: World) -> None:
    world.transport.text = "不是 JSON"
    response = await world.ask()
    assert response.status_code == 502


async def test_empty_question_and_empty_category_list_are_rejected(world: World) -> None:
    assert (await world.ask("   ")).status_code == 400
    assert (await world.ask("預算審查", [])).status_code == 400
    assert world.transport.generate_calls == []


async def test_each_question_is_independent(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    await world.ask("預算審查何時舉行")
    await world.ask("那是誰提的")
    first, second = world.transport.generate_calls
    assert "何時舉行" in first["prompt"]
    assert "那是誰提的" in second["prompt"] and "何時舉行" not in second["prompt"]
    assert "預算審查[S1]" not in second["prompt"]


async def test_cost_is_null_when_the_answer_model_has_no_price(world: World) -> None:
    await world.client.patch("/api/v1/settings/", json={"text_model": "unpriced-model"})
    world.transport.text = answer_with("預算審查[S1]")
    body = (await world.ask()).json()
    assert body["status"] == "answered" and body["cost_usd"] is None


async def test_cost_adds_the_query_embedding_and_the_answer(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    body = (await world.ask()).json()
    assert body["cost_usd"] == pytest.approx(0.006002)


async def test_unreadable_key_with_no_candidates_reports_the_key_reason(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport
) -> None:
    from app.models import AppSetting
    from app.services import settings as settings_service

    world = World(client, kb_dir, tmp_path, fake_transport)
    await world.item("會議", "週會", "預算審查在週三", None)
    async with async_session_factory() as db:
        db.add(AppSetting(key=settings_service.KEY_SETTING, value=json.dumps({"dpapi": "!!!not-base64"})))
        await db.commit()
    response = await world.ask()
    assert response.status_code == 409
    assert "無法在這個 Windows 帳戶解開" in response.json()["detail"]
    assert fake_transport.total_calls == 0


@pytest.mark.parametrize("busy", ["running", "queued"])
async def test_running_or_queued_items_are_not_retrieved_and_are_counted_excluded(
    world: World, monkeypatch: pytest.MonkeyPatch, busy: str
) -> None:
    item_id = world.ids["週會"]
    snapshot = ([], [item_id]) if busy == "running" else ([item_id], [])
    monkeypatch.setattr(jobs, "queue_snapshot", lambda: snapshot)
    world.transport.text = answer_with("預算審查[S1]")
    body = (await world.ask("預算審查")).json()
    prompt = world.transport.generate_calls[-1]["prompt"]
    assert "週三" not in prompt and "週五" in prompt  # 週會含「預算審查」但正在索引,不進依據帳
    assert body["excluded_items"] == 1


async def test_ledger_is_filled_from_in_scope_candidates_even_when_out_of_scope_ranks_higher(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.qa import ask as ask_service
    from app.services.qa.ask import LEDGER_SIZE

    def vector(text: str, dims: int) -> list[float]:
        """範圍外(分類「外」)的向量與問題完全同向(餘弦 1);範圍內(分類「內」)多一軸(餘弦 0.707)。"""
        out = [0.0] * dims
        out[0] = 1.0 if "預算審查" in text else 0.0
        out[1] = 1.0 if "內" in text else 0.0
        if not any(out):
            out[dims - 1] = 0.1
        return out

    fake_transport.vector_fn = vector
    await client.put("/api/v1/settings/key", json={"key": KEY})
    world = World(client, kb_dir, tmp_path, fake_transport)
    in_scope = out_of_scope = LEDGER_SIZE + 4
    for n in range(in_scope):
        await world.item("內", f"內{n:02d}", f"預算審查第{n}號", None)
    for n in range(out_of_scope):
        await world.item("外", f"外{n:02d}", f"預算審查預算審查預算審查第{n}號", None)  # 字面分數也較高
    await world.build_index()
    # 每路只取 14 名:範圍外有 14 段、分數兩路都較高;若先排名再濾範圍,兩路前 14 名全是範圍外,依據帳會是空的。
    monkeypatch.setattr(ask_service, "ROUTE_TOP", in_scope)
    world.transport.text = answer_with("預算審查[S1]")
    response = await world.ask("預算審查", [world.categories["內"]])
    assert response.status_code == 200
    titles = ledger_titles(world.transport.generate_calls[-1]["prompt"])
    assert len(titles) == min(LEDGER_SIZE, in_scope) == LEDGER_SIZE
    assert all(title.startswith("內") for title in titles.values())


async def test_matrix_dims_not_matching_the_metadata_blocks_asking_instead_of_a_500(world: World) -> None:
    import numpy as np

    npy = world.kb_dir / ".index" / "vectors" / "vectors.npy"
    np.save(npy, np.load(npy)[:, :512])  # 說明檔仍寫 768
    response = await world.ask()
    assert response.status_code == 409
    assert "索引過期" in response.json()["detail"]
    assert world.transport.generate_calls == []


@pytest.mark.parametrize("busy", ["running", "queued"])
async def test_key_set_and_only_busy_items_says_indexing_in_progress_not_not_built(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch, busy: str
) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    world = World(client, kb_dir, tmp_path, fake_transport)
    with monkeypatch.context() as quiet:
        quiet.setattr(jobs, "kick", lambda item_ids: None)
        await world.item("會議", "週會", "預算審查在週三", None)
    item_id = world.ids["週會"]
    snapshot = ([], [item_id]) if busy == "running" else ([item_id], [])
    monkeypatch.setattr(jobs, "queue_snapshot", lambda: snapshot)
    response = await world.ask()
    assert response.status_code == 409
    assert "索引進行中" in response.json()["detail"]
    assert "尚未建立索引" not in response.json()["detail"]
    assert fake_transport.total_calls == 0


# --- 階段 4:文件出處(design D8) ---


@pytest.fixture
async def doc_world(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport
) -> World:
    """分類「講義」:三頁 PDF(第 2 頁含「年度預算上限」)與一份 .txt(行 1、空行 2、行 3 含「出差申請流程」)。"""
    from app.llm.transport import TransportUsage
    from tests.unit.doc_helpers import import_doc, write_doc
    from tests.unit.pdf_fixture import cjk_identity_pages_pdf

    fake_transport.vector_fn = keyword_vector(["年度預算上限", "出差申請流程"])
    fake_transport.embed_input_tokens = EMBED_TOKENS
    fake_transport.usage = TransportUsage(*ANSWER_USAGE)
    result = World(client, kb_dir, tmp_path, fake_transport)
    await client.put("/api/v1/settings/key", json={"key": KEY})
    category = await new_category(client, "講義")
    result.categories["講義"] = category
    pdf = cjk_identity_pages_pdf(["封面與目錄頁面說明文件", "本年度預算上限由財務部門於三月確認", "附錄與參考資料清單說明文件"])
    write_doc(tmp_path / "docs", "講義.pdf", pdf)
    write_doc(tmp_path / "docs", "筆記.txt", "會議筆記\n\n出差申請流程在週五截止\n".encode())
    result.ids["講義"] = await import_doc(client, tmp_path / "docs", "講義.pdf", category)
    result.ids["筆記"] = await import_doc(client, tmp_path / "docs", "筆記.txt", category)
    await result.build_index()
    return result


async def test_prompt_marks_the_pdf_page_and_the_source_carries_it(doc_world: World) -> None:
    doc_world.transport.text = answer_with("上限見[S1]")
    body = (await doc_world.ask("年度預算上限")).json()
    prompt = doc_world.transport.generate_calls[-1]["prompt"]
    assert re.search(r"\[S1\][^\n]*\|位置:第 2 頁\n", prompt)
    assert body["status"] == "answered"
    source = body["sources"][0]
    assert source["item_id"] == doc_world.ids["講義"]
    assert (source["kind"], source["doc_type"], source["page"], source["timed"], source["start_ms"]) == (
        "document",
        "pdf",
        2,
        False,
        None,
    )
    assert source["heading_path"] is None


async def test_txt_source_carries_the_line_range_and_no_page(doc_world: World) -> None:
    doc_world.transport.text = answer_with("週五截止[S1]")
    body = (await doc_world.ask("出差申請流程")).json()
    prompt = doc_world.transport.generate_calls[-1]["prompt"]
    assert "|位置:第 1–3 行\n" in prompt
    source = body["sources"][0]
    assert source["item_id"] == doc_world.ids["筆記"]
    assert (source["kind"], source["doc_type"], source["line_from"], source["line_to"], source["page"]) == (
        "document",
        "txt",
        1,
        3,
        None,
    )


async def test_recording_source_keeps_its_fields_and_has_null_document_fields(world: World) -> None:
    world.transport.text = answer_with("[S1]")
    body = (await world.ask("預算審查", [world.categories["會議"]])).json()
    source = next(s for s in body["sources"] if s["item_id"] == world.ids["週會"])
    assert (source["kind"], source["timed"], source["start_ms"]) == ("recording", True, 75500)
    assert [source[k] for k in ("doc_type", "page", "heading_path", "line_from", "line_to")] == [None] * 5


@pytest.fixture
async def heading_world(
    client: AsyncClient, kb_dir: Path, tmp_path: Path, fake_transport: FakeTransport
) -> World:
    """分類「文件」:docx(第二章 > 2.1 預算,內文「預算下週審查」)與 md(# 甲 > ## 乙,第 2–3 行)。"""
    import io

    from docx import Document

    from app.llm.transport import TransportUsage
    from tests.unit.doc_helpers import import_doc, write_doc

    fake_transport.vector_fn = keyword_vector(["預算下週審查", "年度出差核銷"])
    fake_transport.embed_input_tokens = EMBED_TOKENS
    fake_transport.usage = TransportUsage(*ANSWER_USAGE)
    result = World(client, kb_dir, tmp_path, fake_transport)
    await client.put("/api/v1/settings/key", json={"key": KEY})
    category = await new_category(client, "文件")
    document = Document()
    document.add_heading("第二章", 1)
    document.add_heading("2.1 預算", 2)
    document.add_paragraph("預算下週審查")
    buffer = io.BytesIO()
    document.save(buffer)
    write_doc(tmp_path / "docs", "報告.docx", buffer.getvalue())
    write_doc(tmp_path / "docs", "規定.md", "# 甲\n## 乙\n年度出差核銷規定如下\n".encode())
    result.ids["報告"] = await import_doc(client, tmp_path / "docs", "報告.docx", category)
    result.ids["規定"] = await import_doc(client, tmp_path / "docs", "規定.md", category)
    await result.build_index()
    return result


async def test_docx_source_prompt_and_heading_path(heading_world: World) -> None:
    heading_world.transport.text = answer_with("下週審查[S1]")
    body = (await heading_world.ask("預算下週審查")).json()
    prompt = heading_world.transport.generate_calls[-1]["prompt"]
    assert "|位置:章節:第二章 > 2.1 預算\n" in prompt
    source = body["sources"][0]
    assert source["item_id"] == heading_world.ids["報告"]
    assert (source["kind"], source["doc_type"], source["heading_path"]) == (
        "document",
        "docx",
        ["第二章", "2.1 預算"],
    )
    assert source["page"] is None


async def test_md_source_prompt_has_heading_path_and_line_range(heading_world: World) -> None:
    heading_world.transport.text = answer_with("核銷規定[S1]")
    body = (await heading_world.ask("年度出差核銷")).json()
    prompt = heading_world.transport.generate_calls[-1]["prompt"]
    assert "|位置:章節:甲 > 乙,第 2–3 行\n" in prompt
    source = body["sources"][0]
    assert source["item_id"] == heading_world.ids["規定"]
    assert (source["doc_type"], source["heading_path"], source["line_from"], source["line_to"]) == (
        "md",
        ["甲", "乙"],
        2,
        3,
    )


# --- ask-conversations:對話、接續提問、改寫 ---


@pytest.fixture(autouse=True)
async def _fresh_conversations() -> None:
    from sqlalchemy import delete

    from app.models import Conversation

    async with async_session_factory() as db:
        await db.execute(delete(Conversation))
        await db.commit()


def rewrite_or_answer(
    world: World, rewrite_text: str, answer_text: str, *, answer_error: BaseException | None = None
) -> None:
    """依 system 區分改寫與回答的假傳輸層回應;改寫(1000 輸入 token)費用 0.0015。"""
    from app.llm.transport import TransportUsage
    from app.services.qa.rewrite import REWRITE_SYSTEM

    def handler(call: dict[str, Any]) -> str:
        if call["system"] == REWRITE_SYSTEM:
            world.transport.usage = TransportUsage(1000, 0, 0)
            return rewrite_text
        if answer_error is not None:
            raise answer_error
        world.transport.usage = TransportUsage(*ANSWER_USAGE)
        return answer_text

    world.transport.generate_handler = handler


async def ask_in(
    world: World, question: str, conversation_id: int | None, category_ids: list[int] | None = None
) -> httpx.Response:
    return await world.client.post(
        "/api/v1/ask/",
        json={"question": question, "category_ids": category_ids, "conversation_id": conversation_id},
    )


async def table_counts() -> tuple[int, int, int]:
    from sqlalchemy import func

    from app.models import Conversation, ConversationTurn, TurnSource

    async with async_session_factory() as db:
        counts = [
            (await db.execute(select(func.count()).select_from(model))).scalar_one()
            for model in (Conversation, ConversationTurn, TurnSource)
        ]
    return counts[0], counts[1], counts[2]


async def test_ask_without_conversation_id_creates_one_that_reads_back_identically(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    body = (await world.ask("預算審查何時舉行")).json()
    assert isinstance(body["conversation_id"], int)
    conversation = (await world.client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
    assert conversation["title"] == "預算審查何時舉行"
    assert len(conversation["turns"]) == 1
    stored = conversation["turns"][0]
    assert stored == body["turn"]
    assert stored["seq"] == 1 and stored["standalone_question"] is None and stored["rewrite_fallback"] is False
    assert stored["answer"] == body["answer"] and stored["cost_usd"] == body["cost_usd"]
    assert [s["code"] for s in stored["sources"]] == [s["code"] for s in body["sources"]]
    assert all(s["available"] for s in stored["sources"])
    assert stored["category_ids"] is None and stored["category_names"] is None


async def test_follow_up_rewrites_with_history_and_answers_without_it(world: World) -> None:
    world.transport.text = answer_with("第一輪獨有的回答甲乙丙[S1]")
    first = (await world.ask("預算審查何時舉行")).json()
    other = (await world.ask("無關的另一段對話")).json()  # 讓第一段之後不在最上方
    rewrite_or_answer(world, json.dumps({"standalone_question": "預算審查是誰提的"}), answer_with("他提的[S1]"))
    second = await ask_in(world, "那是誰提的", first["conversation_id"])
    assert second.status_code == 200
    rewrite_call, answer_call = world.transport.generate_calls[-2:]
    assert "預算審查何時舉行" in rewrite_call["prompt"] and "第一輪獨有的回答甲乙丙" in rewrite_call["prompt"]
    assert "[S1]" not in rewrite_call["prompt"]
    assert "預算審查是誰提的" in answer_call["prompt"]
    assert "預算審查何時舉行" not in answer_call["prompt"] and "第一輪獨有的回答甲乙丙" not in answer_call["prompt"]
    turn = second.json()["turn"]
    assert (turn["seq"], turn["question"], turn["standalone_question"]) == (2, "那是誰提的", "預算審查是誰提的")
    assert second.json()["conversation_id"] == first["conversation_id"]
    listing = (await world.client.get("/api/v1/conversations/")).json()
    assert listing[0]["id"] == first["conversation_id"] and listing[0]["turn_count"] == 2
    assert listing[1]["id"] == other["conversation_id"]


async def test_a_bad_rewrite_falls_back_to_the_original_question(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    cid = (await world.ask("預算審查何時舉行")).json()["conversation_id"]
    rewrite_or_answer(world, "{}", answer_with("好[S1]"))
    response = await ask_in(world, "那是誰提的", cid)
    assert response.status_code == 200
    turn = response.json()["turn"]
    assert turn["rewrite_fallback"] is True and turn["standalone_question"] is None
    assert "那是誰提的" in world.transport.generate_calls[-1]["prompt"]


async def conversation_snapshot() -> list[dict[str, Any]]:
    """所有對話(標題、建立與更新時間)與每一輪的完整內容,用來比對「沒有被新增或修改」。"""
    from app.models import Conversation, ConversationTurn

    async with async_session_factory() as db:
        conversations = list((await db.execute(select(Conversation).order_by(Conversation.id))).scalars())
        turns = list(
            (await db.execute(select(ConversationTurn).order_by(ConversationTurn.id))).scalars()
        )
        return [
            {"title": c.title, "created_at": c.created_at, "updated_at": c.updated_at} for c in conversations
        ] + [
            {col.name: getattr(t, col.name) for col in ConversationTurn.__table__.columns} for t in turns
        ]


@pytest.mark.parametrize("continuing", [False, True])
async def test_a_failed_answer_saves_nothing(world: World, continuing: bool) -> None:
    cid = None
    if continuing:
        world.transport.text = answer_with("預算審查[S1]")
        cid = (await world.ask("預算審查何時舉行")).json()["conversation_id"]
        renamed = await world.client.patch(f"/api/v1/conversations/{cid}", json={"title": "自訂標題"})
        assert renamed.status_code == 200
    before = await table_counts()
    snapshot = await conversation_snapshot()
    rewrite_or_answer(
        world, json.dumps({"standalone_question": "預算審查是誰提的"}), "", answer_error=FakeApiError(503)
    )
    response = await ask_in(world, "預算審查是誰提的", cid)
    assert response.status_code == 503
    assert await table_counts() == before
    # 規格是 MUST NOT 新增或修改:標題、updated_at、既有輪次的每個欄位都不變
    assert await conversation_snapshot() == snapshot


async def test_blocked_and_not_found_answers_are_saved_and_read_back(world: World) -> None:
    world.transport.text = answer_with("週三審查[S4]")  # 代號超出依據帳 → blocked
    blocked = (await world.ask("預算審查")).json()
    assert blocked["status"] == "blocked"
    world.transport.text = answer_with("瞎掰[S9]", found=False)
    missing = (await world.ask("預算審查")).json()
    assert missing["status"] == "not_found"
    for body in (blocked, missing):
        stored = (await world.client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
        assert len(stored["turns"]) == 1
        turn = stored["turns"][0]
        assert turn == body["turn"]
        assert turn["status"] == body["status"] and turn["answer"] is None and turn["sources"] == []
        assert turn["cost_usd"] == pytest.approx(body["cost_usd"])
    assert "S4" in blocked["turn"]["reason"] and blocked["turn"]["reason"] == blocked["reason"]
    assert missing["turn"]["reason"] == missing["reason"]


async def test_a_network_failure_while_rewriting_saves_nothing_and_reports_the_reason(world: World) -> None:
    from app.services.qa.rewrite import REWRITE_SYSTEM

    world.transport.text = answer_with("預算審查[S1]")
    cid = (await world.ask("預算審查何時舉行")).json()["conversation_id"]
    before = await table_counts()
    snapshot = await conversation_snapshot()
    calls_before = len(world.transport.generate_calls)

    def handler(call: dict[str, Any]) -> str:
        if call["system"] == REWRITE_SYSTEM:
            raise httpx.ConnectError("x")
        return answer_with("不應被呼叫[S1]")

    world.transport.generate_handler = handler
    response = await ask_in(world, "那是誰提的", cid)
    assert response.status_code == 503 and "連不上" in response.json()["detail"]
    assert len(world.transport.generate_calls) == calls_before + 1  # 只有改寫那一次,沒有往下生成回答
    assert await table_counts() == before
    assert await conversation_snapshot() == snapshot


async def test_the_rewrite_prompt_carries_only_the_last_three_turns(world: World) -> None:
    world.transport.text = answer_with("回答一[S1]")
    cid = (await world.ask("第一輪問題甲")).json()["conversation_id"]
    for label in ("改寫二", "改寫三", "改寫四"):
        rewrite_or_answer(world, json.dumps({"standalone_question": label}), answer_with("好[S1]"))
        assert (await ask_in(world, f"原問題{label}", cid)).status_code == 200
    rewrite_or_answer(world, json.dumps({"standalone_question": "改寫五"}), answer_with("好[S1]"))
    assert (await ask_in(world, "原問題五", cid)).status_code == 200
    rewrite_prompt = world.transport.generate_calls[-2]["prompt"]
    assert all(label in rewrite_prompt for label in ("改寫二", "改寫三", "改寫四"))
    assert "第一輪問題甲" not in rewrite_prompt and "回答一" not in rewrite_prompt


async def test_unknown_conversation_is_404_and_calls_no_gemini(world: World) -> None:
    usage_before = len(await usage_rows())
    response = await ask_in(world, "預算審查", 999999)
    assert response.status_code == 404 and response.json()["detail"] == "找不到這段對話"
    assert world.transport.generate_calls == [] and world.transport.embed_calls == []
    assert len(await usage_rows()) == usage_before


async def test_each_turn_keeps_its_own_scope_and_retrieves_only_inside_it(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    meeting, lecture = world.categories["會議"], world.categories["講座"]
    cid = (await world.ask("預算審查", [meeting])).json()["conversation_id"]
    rewrite_or_answer(world, json.dumps({"standalone_question": "預算審查"}), answer_with("週五[S1]"))
    await ask_in(world, "那講座呢", cid, [lecture])
    prompt = world.transport.generate_calls[-1]["prompt"]
    assert "週五" in prompt and "週三" not in prompt and "天氣" not in prompt
    turns = (await world.client.get(f"/api/v1/conversations/{cid}")).json()["turns"]
    assert [(t["category_ids"], t["category_names"]) for t in turns] == [
        ([meeting], ["會議"]),
        ([lecture], ["講座"]),
    ]


async def test_cost_sums_rewrite_embedding_and_answer(world: World) -> None:
    world.transport.text = answer_with("預算審查[S1]")
    cid = (await world.ask("預算審查何時舉行")).json()["conversation_id"]
    world.transport.embed_input_tokens = 500  # 嵌入 500×0.20/1e6 = 0.0001
    rewrite_or_answer(world, json.dumps({"standalone_question": "預算審查是誰提的"}), answer_with("好[S1]"))
    body = (await ask_in(world, "那是誰提的", cid)).json()
    assert body["cost_usd"] == pytest.approx(0.0015 + 0.0001 + 0.006)  # 改寫 1000×1.50/1e6
    assert body["turn"]["cost_usd"] == pytest.approx(body["cost_usd"])


async def test_deleting_a_cited_item_makes_only_its_source_unavailable(world: World) -> None:
    world.transport.text = answer_with("[S1][S2][S3]")
    body = (await world.ask("預算審查")).json()
    assert len(body["sources"]) == 3
    assert (await world.client.delete(f"/api/v1/items/{world.ids['週會']}")).status_code == 204
    stored = (await world.client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
    sources = stored["turns"][0]["sources"]
    gone = [s for s in sources if not s["available"]]
    assert len(gone) == 1 and gone[0]["item_id"] is None and gone[0]["title"] == "週會"
    assert all(s["available"] and s["item_id"] is not None for s in sources if s is not gone[0])


async def test_sources_survive_an_index_rebuild_unchanged(world: World) -> None:
    from app.models import Segment

    world.transport.text = answer_with("[S1][S2][S3]")
    body = (await world.ask("預算審查")).json()
    cid = body["conversation_id"]
    before = (await world.client.get(f"/api/v1/conversations/{cid}")).json()["turns"][0]["sources"]
    async with async_session_factory() as db:  # 模擬重算:段落全部刪掉重建,id 全換
        old = list((await db.execute(select(Segment))).scalars())
        old_ids = {s.id for s in old}
        columns = [c.name for c in Segment.__table__.columns]
        copies = [{**{c: getattr(s, c) for c in columns}, "id": s.id + 1000} for s in old]
        for s in old:
            await db.delete(s)
        await db.flush()
        db.add_all([Segment(**row) for row in copies])
        await db.commit()
    assert {row["id"] for row in copies} and not ({row["id"] for row in copies} & old_ids)
    after = (await world.client.get(f"/api/v1/conversations/{cid}")).json()["turns"][0]["sources"]
    assert after == before
    meeting = next(s for s in after if s["title"] == "週會")
    assert (meeting["start_ms"], meeting["end_ms"], meeting["timed"]) == (75500, 80000, True)


# --- 等待辨識的 PDF(pdf-ocr D5) ---


async def test_only_pdfs_without_text_says_recognition_is_needed(
    client: AsyncClient, kb_dir: Path, fake_transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    await add_pdf(kb_dir, scanned_pdf(1), "掃描")
    response = await client.post("/api/v1/ask/", json={"question": "預算審查何時舉行"})
    assert response.status_code == 409
    assert response.json()["detail"] == "這些文件還沒有辨識出文字,請先完成 PDF 文字辨識。"
    assert fake_transport.total_calls == 0


async def test_a_pdf_waiting_for_text_is_counted_as_left_out(world: World, kb_dir: Path) -> None:
    before = (await world.ask()).json()["excluded_items"]
    scanned = await add_pdf(kb_dir, scanned_pdf(1), "掃描")
    async with async_session_factory() as db:
        await segments_service.ensure_segments(db, scanned.item_id)
    response = await world.ask()
    assert response.status_code == 200
    assert response.json()["excluded_items"] == before + 1


async def test_a_mixed_pdf_still_being_recognised_stays_out_of_answers_and_is_counted(
    world: World, kb_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeOcr(monkeypatch)
    before = (await world.ask()).json()["excluded_items"]
    # 掃描頁用假 OCR 認得出頁碼的那一種
    data = build_pdf([TEXT_1, TEXT_2, page_spec(3), TEXT_4])
    mixed = await add_pdf(kb_dir, data, "混合")
    async with async_session_factory() as db:
        await segments_service.ensure_segments(db, mixed.item_id)  # 文字層的頁先索引過
    jobs.kick([mixed.item_id])
    await asyncio.wait_for(jobs.wait_idle(), 30)
    gate = fake.stall(3)
    worker.enqueue(mixed.item_id)
    try:
        await asyncio.wait_for(fake.started[3].wait(), 30)
        world.transport.text = answer_with("[S1]")
        response = await world.ask()
        assert response.status_code == 200
        assert response.json()["excluded_items"] == before + 1
        assert "混合" not in [s["title"] for s in response.json()["sources"]]
        assert "第一頁第一行預算審查會議紀錄" not in world.transport.generate_calls[-1]["prompt"]
    finally:
        gate.set()
        await worker.stop()
