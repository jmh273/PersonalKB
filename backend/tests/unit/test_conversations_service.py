"""對話服務(不經 Gemini):標題、搜尋、排序、改名、最近前文。"""

from collections.abc import AsyncIterator
from datetime import datetime

import pytest
from sqlalchemy import delete

from app.database import async_session_factory
from app.models import Conversation
from app.services.library.errors import InvalidInputError, NotFoundError
from app.services.qa import conversations as svc


@pytest.fixture(autouse=True)
async def _fresh() -> AsyncIterator[None]:
    async def purge() -> None:
        async with async_session_factory() as db:
            await db.execute(delete(Conversation))
            await db.commit()

    await purge()
    yield
    await purge()


def turn_data(
    question: str = "問題", answer: str | None = "回答", standalone: str | None = None
) -> svc.TurnData:
    return svc.TurnData(
        question=question,
        standalone_question=standalone,
        rewrite_fallback=False,
        category_ids=None,
        category_names=None,
        status="answered",
        answer=answer,
        reason=None,
        excluded_items=0,
        cost_usd=None,
    )


async def make(data: svc.TurnData, when: datetime | None = None) -> int:
    async with async_session_factory() as db:
        conversation, _ = await svc.append_turn(db, None, data, now=when)
        return conversation.id


async def listed(q: str | None = None) -> list[str]:
    async with async_session_factory() as db:
        return [c.title for c, _n in await svc.list_conversations(db, q)]


def test_default_title_literal_cases() -> None:
    assert svc.default_title("預算何時審查") == "預算何時審查"
    assert svc.default_title("  第一行\n第二行  ") == "第一行 第二行"
    assert svc.default_title("字" * 31) == "字" * 30 + "…"
    assert svc.default_title("字" * 30) == "字" * 30


async def test_search_hits_title_question_standalone_and_answer() -> None:
    await make(turn_data("標題命中詞", answer="x"))
    await make(turn_data("無關一", answer="回答裡有蘋果"))
    async with async_session_factory() as db:  # 第三段:只有改寫後的問題含關鍵字
        conv, _ = await svc.append_turn(db, None, turn_data("無關二", answer="x"))
        await svc.append_turn(db, conv.id, turn_data("接續", answer="x", standalone="改寫含香蕉"))
    assert await listed("標題命中") == ["標題命中詞"]
    assert await listed("蘋果") == ["無關一"]
    assert await listed("香蕉") == ["無關二"]
    async with async_session_factory() as db:  # 問題:第二輪的原問題
        conv, _ = await svc.append_turn(db, None, turn_data("首輪", answer="x"))
        await svc.append_turn(db, conv.id, turn_data("第二輪獨特問法", answer="x"))
    assert await listed("獨特問法") == ["首輪"]


async def test_search_escapes_like_wildcards_and_ignores_ascii_case() -> None:
    await make(turn_data("只含50的問題", answer="x"))
    await make(turn_data("成長50%的原因", answer="x"))
    await make(turn_data("contains abc here", answer="x"))
    assert await listed("50%") == ["成長50%的原因"]
    assert await listed("a_c") == []
    assert await listed("ABC") == ["contains abc here"]


async def test_blank_query_lists_everything() -> None:
    await make(turn_data("甲"))
    await make(turn_data("乙"))
    assert len(await listed("   ")) == 2
    assert len(await listed(None)) == 2


async def test_order_is_updated_at_desc_then_id_desc() -> None:
    old = await make(turn_data("舊"), datetime(2026, 1, 1))
    await make(turn_data("同時一"), datetime(2026, 2, 1))
    await make(turn_data("同時二"), datetime(2026, 2, 1))
    assert await listed() == ["同時二", "同時一", "舊"]
    async with async_session_factory() as db:
        await svc.append_turn(db, old, turn_data("接續"), now=datetime(2026, 3, 1))
    assert (await listed())[0] == "舊"


async def test_retitle_keeps_updated_at_and_validates() -> None:
    stamp = datetime(2026, 1, 1)
    cid = await make(turn_data("原題"), stamp)
    async with async_session_factory() as db:
        renamed = await svc.retitle(db, cid, "  新標題  ")
        assert renamed.title == "新標題" and renamed.updated_at == stamp
        with pytest.raises(InvalidInputError, match="標題不可為空"):
            await svc.retitle(db, cid, "   ")
        with pytest.raises(InvalidInputError, match="標題最多 100 字"):
            await svc.retitle(db, cid, "字" * 101)
        assert (await svc.retitle(db, cid, "字" * 100)).title == "字" * 100
        with pytest.raises(NotFoundError, match="找不到這段對話"):
            await svc.retitle(db, 999999, "x")


async def test_recent_history_returns_last_n_turns_in_order() -> None:
    async with async_session_factory() as db:
        conv, _ = await svc.append_turn(db, None, turn_data("q1"))
        for n in range(2, 6):
            await svc.append_turn(db, conv.id, turn_data(f"q{n}"))
        history = await svc.recent_history(db, conv.id, 3)
        assert [(t.seq, t.question) for t in history] == [(3, "q3"), (4, "q4"), (5, "q5")]
        with pytest.raises(NotFoundError):
            await svc.recent_history(db, 999999, 3)


async def test_delete_removes_conversation_and_missing_raises() -> None:
    cid = await make(turn_data("要刪"))
    async with async_session_factory() as db:
        await svc.delete_conversation(db, cid)
        with pytest.raises(NotFoundError):
            await svc.get_conversation(db, cid)
        with pytest.raises(NotFoundError):
            await svc.delete_conversation(db, cid)
