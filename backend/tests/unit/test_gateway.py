"""Gemini 閘道:沒金鑰不呼叫、失敗分類、每次呼叫都記用量(假傳輸層,不打真 API)。"""

import json

import httpx
import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway
from app.llm.pricing import EMBEDDING_DIMS
from app.llm.transport import TransportUsage
from app.models import LlmUsage
from app.services import settings as settings_service
from tests.fakes.fake_transport import FakeApiError, FakeTransport

KEY = "k" * 35 + "WXYZ"
SCHEMA = {"type": "object"}
ANSWER = json.dumps({"found": True, "answer": "週三審查[S1]"})


async def _set_key() -> None:
    async with async_session_factory() as db:
        await settings_service.save_key(db, KEY)


async def _usage_rows() -> list[LlmUsage]:
    async with async_session_factory() as db:
        return list((await db.execute(select(LlmUsage).order_by(LlmUsage.id))).scalars())


def _gateway(transport: FakeTransport) -> LlmGateway:
    return LlmGateway(transport, async_session_factory)


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def test_no_key_means_no_call(fake_transport: FakeTransport) -> None:
    gateway = _gateway(fake_transport)
    with pytest.raises(LlmError) as generated:
        await gateway.generate_json("answer", "s", "p", SCHEMA)
    with pytest.raises(LlmError) as embedded:
        await gateway.embed("index_embedding", ["甲"])
    assert generated.value.code == "no_key" and embedded.value.code == "no_key"
    assert "尚未設定 Gemini 金鑰" in generated.value.message
    assert fake_transport.total_calls == 0
    assert await _usage_rows() == []


@pytest.mark.parametrize(
    ("status", "code"),
    [(429, "quota"), (401, "invalid_key"), (403, "invalid_key"), (500, "server"), (404, "bad_response")],
)
async def test_http_status_classification(status: int, code: str, fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.error = FakeApiError(status, f"boom {KEY}")
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).generate_json("answer", "s", "p", SCHEMA)
    assert caught.value.code == code
    assert KEY not in caught.value.message and KEY not in str(caught.value)


async def test_http_400_api_key_not_valid_is_an_invalid_key(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.error = FakeApiError(400, "API key not valid. Please pass a valid API key.")
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).generate_json("answer", "s", "p", SCHEMA)
    assert caught.value.code == "invalid_key"


@pytest.mark.parametrize("exc", [httpx.ConnectError("no route"), TimeoutError()])
async def test_connection_and_timeout_are_network(exc: BaseException, fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.error = exc
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).embed("index_embedding", ["甲"])
    assert caught.value.code == "network"


async def test_successful_answer_is_recorded_with_tokens_and_price(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.text = ANSWER
    fake_transport.usage = TransportUsage(1000, 200, 300)
    result = await _gateway(fake_transport).generate_json("answer", "s", "p", SCHEMA)
    assert result.data == {"found": True, "answer": "週三審查[S1]"}
    assert result.usage.cost_usd == pytest.approx(0.006)
    [row] = await _usage_rows()
    assert (row.purpose, row.model, row.ok, row.error_code, row.estimated) == (
        "answer", "gemini-3.5-flash", True, None, False,
    )  # fmt: skip
    assert (row.input_tokens, row.output_tokens, row.thinking_tokens) == (1000, 200, 300)
    assert (row.price_input, row.price_output) == (1.5, 9.0)
    assert row.cost_usd == pytest.approx(0.006)
    assert fake_transport.generate_calls[0]["api_key"] == KEY


async def test_non_json_answer_is_bad_response_but_still_recorded(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.text = "這不是 JSON"
    fake_transport.usage = TransportUsage(1000, 200, 300)
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).generate_json("answer", "s", "p", SCHEMA)
    assert caught.value.code == "bad_response"
    assert caught.value.cost_usd == pytest.approx(0.006)
    [row] = await _usage_rows()
    assert (row.ok, row.error_code) == (False, "bad_response")
    assert (row.input_tokens, row.output_tokens, row.thinking_tokens) == (1000, 200, 300)


async def test_fewer_vectors_than_texts_is_bad_response(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.vector_count_delta = -1
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).embed("index_embedding", ["甲", "乙", "丙"])
    assert caught.value.code == "bad_response"
    [row] = await _usage_rows()
    assert (row.ok, row.error_code) == (False, "bad_response")


async def test_wrong_dimension_is_bad_response(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.dims_override = 10
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).embed("index_embedding", ["甲"])
    assert caught.value.code == "bad_response"


async def test_missing_token_count_then_count_tokens_failing_is_estimated(
    fake_transport: FakeTransport,
) -> None:
    await _set_key()
    fake_transport.count_error = httpx.ConnectError("x")
    result = await _gateway(fake_transport).embed("index_embedding", ["甲乙丙", "丁戊"])
    [row] = await _usage_rows()
    assert row.estimated is True and row.ok is True
    assert row.input_tokens == 5  # 5 個字元 × 每字 1 token
    assert result.usage.input_tokens == 5


async def test_count_tokens_is_used_when_the_response_has_no_token_count(
    fake_transport: FakeTransport,
) -> None:
    await _set_key()
    fake_transport.count_tokens_value = 11
    await _gateway(fake_transport).embed("index_embedding", ["甲"])
    [row] = await _usage_rows()
    assert (row.input_tokens, row.estimated) == (11, False)


async def test_embedding_cost_uses_only_the_input_price(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.embed_input_tokens = 5000
    result = await _gateway(fake_transport).embed("query_embedding", ["甲"])
    [row] = await _usage_rows()
    assert row.cost_usd == pytest.approx(0.001)
    assert (row.price_input, row.price_output) == (0.2, None)
    assert result.usage.cost_usd == pytest.approx(0.001)


async def test_transport_failure_records_zero_tokens_as_estimated(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.error = FakeApiError(500)
    with pytest.raises(LlmError):
        await _gateway(fake_transport).generate_json("answer", "s", "p", SCHEMA)
    [row] = await _usage_rows()
    assert (row.input_tokens, row.output_tokens, row.thinking_tokens) == (0, 0, 0)
    assert (row.estimated, row.ok, row.error_code) == (True, False, "server")


async def test_programming_errors_are_not_gemini_failures(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.error = AssertionError("守門")
    with pytest.raises(AssertionError):
        await _gateway(fake_transport).embed("index_embedding", ["甲"])
    assert await _usage_rows() == []


async def test_vectors_are_l2_normalized(fake_transport: FakeTransport) -> None:
    await _set_key()
    result = await _gateway(fake_transport).embed("query_embedding", ["甲"])
    expected = [0.6, 0.8] + [0.0] * (EMBEDDING_DIMS - 2)
    assert result.vectors == [pytest.approx(expected)]


async def test_embeds_in_batches_of_100_each_recorded(fake_transport: FakeTransport) -> None:
    await _set_key()
    fake_transport.embed_input_tokens = 10
    result = await _gateway(fake_transport).embed("index_embedding", [f"文{i}" for i in range(250)])
    assert [len(call["texts"]) for call in fake_transport.embed_calls] == [100, 100, 50]
    assert len(result.vectors) == 250
    assert len(await _usage_rows()) == 3
    assert result.usage.input_tokens == 30


# --- 語音轉寫(design D8):費用一律記未知 ---

WAV = b"RIFF" + bytes(40)
TEXT_SCHEMA = {"type": "object"}


async def test_transcribe_without_key_does_not_touch_the_transport(fake_transport: FakeTransport) -> None:
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).transcribe("transcription", "s", "p", WAV, "audio/wav", TEXT_SCHEMA)
    assert caught.value.code == "no_key"
    assert fake_transport.total_calls == 0
    assert await _usage_rows() == []


async def test_transcribe_records_unknown_cost_but_keeps_the_price_snapshot(
    fake_transport: FakeTransport,
) -> None:
    await _set_key()
    fake_transport.text = json.dumps({"text": "預算何時審查"})
    fake_transport.usage = TransportUsage(3000, 50, 0)
    result = await _gateway(fake_transport).transcribe(
        "transcription", "sys", "prompt", WAV, "audio/wav", TEXT_SCHEMA
    )
    assert result.data == {"text": "預算何時審查"} and result.usage.cost_usd is None
    [row] = await _usage_rows()
    assert (row.purpose, row.ok, row.error_code, row.estimated) == ("transcription", True, None, False)
    assert row.cost_usd is None
    assert (row.price_input, row.price_output) == (1.5, 9.0)
    assert (row.input_tokens, row.output_tokens) == (3000, 50)
    [call] = fake_transport.transcribe_calls
    assert (call["audio_len"], call["mime_type"], call["api_key"]) == (len(WAV), "audio/wav", KEY)
    assert fake_transport.transcribe_audio == [WAV]


async def test_transcribe_timeout_is_network_with_zero_estimated_tokens_and_unknown_cost(
    fake_transport: FakeTransport,
) -> None:
    await _set_key()
    fake_transport.error = TimeoutError()
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).transcribe("transcription", "s", "p", WAV, "audio/wav", TEXT_SCHEMA)
    assert caught.value.code == "network"
    [row] = await _usage_rows()
    assert (row.input_tokens, row.output_tokens, row.estimated, row.ok) == (0, 0, True, False)
    assert row.cost_usd is None  # 不是 0


async def test_transcribe_non_json_is_bad_response_but_still_records_tokens(
    fake_transport: FakeTransport,
) -> None:
    await _set_key()
    fake_transport.text = "不是 JSON"
    fake_transport.usage = TransportUsage(3000, 50, 0)
    with pytest.raises(LlmError) as caught:
        await _gateway(fake_transport).transcribe("transcription", "s", "p", WAV, "audio/wav", TEXT_SCHEMA)
    assert caught.value.code == "bad_response" and caught.value.cost_usd is None
    [row] = await _usage_rows()
    assert (row.ok, row.error_code, row.input_tokens, row.cost_usd) == (False, "bad_response", 3000, None)
