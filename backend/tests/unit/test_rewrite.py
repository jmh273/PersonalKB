"""問題改寫(假傳輸層,不打真 API)。"""

import json
from dataclasses import dataclass

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway
from app.models import LlmUsage
from app.services import settings as settings_service
from app.services.qa import rewrite
from tests.fakes.fake_transport import FakeApiError, FakeTransport

KEY = "k" * 35 + "WXYZ"


@dataclass
class T:
    question: str
    status: str = "answered"
    answer: str | None = None
    standalone_question: str | None = None


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    async with async_session_factory() as db:
        await settings_service.save_key(db, KEY)


async def purposes() -> list[str]:
    async with async_session_factory() as db:
        return [r.purpose for r in (await db.execute(select(LlmUsage).order_by(LlmUsage.id))).scalars()]


def test_strip_codes() -> None:
    assert rewrite.strip_codes("預算[S1]下週[S2][S3]。") == "預算下週。"


def test_long_answer_is_cut_at_500_with_ellipsis() -> None:
    block = rewrite.history_block([T("問", answer="字" * 501)])
    assert "字" * 500 + "…" in block and "字" * 501 not in block
    assert "字" * 500 + "…" not in rewrite.history_block([T("問", answer="字" * 500)])


def test_placeholders_and_rewritten_question_in_history() -> None:
    block = rewrite.history_block(
        [
            T("甲", status="blocked"),
            T("乙", status="not_found"),
            T("丙", answer="好[S2]", standalone_question="改寫的丙"),
        ]
    )
    assert "問題:甲\n回答:(沒有回答)" in block
    assert "問題:乙\n回答:(知識庫裡找不到相關內容)" in block
    assert "問題:改寫的丙\n回答:好" in block and "[S2]" not in block and "問題:丙" not in block


async def test_valid_rewrite_is_used(fake_transport: FakeTransport) -> None:
    fake_transport.text = json.dumps({"standalone_question": "預算審查是誰提的"})
    out = await rewrite.rewrite(LlmGateway(fake_transport, async_session_factory), [T("q", answer="a")], "那是誰提的")
    assert (out.query, out.standalone, out.fallback) == ("預算審查是誰提的", "預算審查是誰提的", False)
    assert "那是誰提的" in fake_transport.generate_calls[0]["prompt"]
    assert await purposes() == ["query_rewrite"]


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        json.dumps({"standalone_question": "  "}),
        json.dumps({"standalone_question": "字" * 501}),
        json.dumps({"standalone_question": 5}),
        "not json",
    ],
)
async def test_bad_rewrites_fall_back_to_the_original_question(
    fake_transport: FakeTransport, text: str
) -> None:
    fake_transport.text = text
    out = await rewrite.rewrite(LlmGateway(fake_transport, async_session_factory), [T("q")], "那是誰提的")
    assert (out.query, out.standalone, out.fallback) == ("那是誰提的", None, True)
    assert await purposes() == ["query_rewrite"]


async def test_other_errors_propagate_and_are_recorded(fake_transport: FakeTransport) -> None:
    fake_transport.generate_error = FakeApiError(503)
    with pytest.raises(LlmError) as caught:
        await rewrite.rewrite(LlmGateway(fake_transport, async_session_factory), [T("q")], "x")
    assert caught.value.code == "server"
    assert await purposes() == ["query_rewrite"]
