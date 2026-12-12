"""語音轉寫服務(假傳輸層,不打真 API)。"""

import json

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway
from app.models import LlmUsage
from app.services import settings as settings_service
from app.services import speech
from app.services.library.errors import InvalidInputError
from tests.fakes.fake_transport import FakeTransport

KEY = "k" * 35 + "WXYZ"
WAV = b"RIFF" + bytes(60)


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    async with async_session_factory() as db:
        await settings_service.save_key(db, KEY)


async def usage_count() -> int:
    async with async_session_factory() as db:
        return len(list((await db.execute(select(LlmUsage))).scalars()))


def gateway(transport: FakeTransport) -> LlmGateway:
    return LlmGateway(transport, async_session_factory)


@pytest.mark.parametrize(
    ("audio", "content_type", "error", "message"),
    [
        (b"", "audio/wav", InvalidInputError, "沒有收到錄音"),
        (b"x" * (speech.MAX_AUDIO_BYTES + 1), "audio/wav", speech.AudioTooLargeError, "錄音太長,請在 2 分鐘內"),
        (WAV, "text/plain", speech.UnsupportedAudioError, "語音格式不支援"),
        (WAV, None, speech.UnsupportedAudioError, "語音格式不支援"),
    ],
)
async def test_rejections_never_reach_gemini_or_the_usage_table(
    fake_transport: FakeTransport, audio: bytes, content_type: str | None, error: type[Exception], message: str
) -> None:
    with pytest.raises(error) as caught:
        await speech.transcribe(gateway(fake_transport), audio, content_type)
    assert message in str(caught.value)
    assert fake_transport.total_calls == 0
    assert await usage_count() == 0


async def test_exactly_the_limit_is_accepted(fake_transport: FakeTransport) -> None:
    fake_transport.text = json.dumps({"text": "好"})
    out = await speech.transcribe(gateway(fake_transport), b"x" * speech.MAX_AUDIO_BYTES, "audio/wav")
    assert out.text == "好"


@pytest.mark.parametrize("content_type", ["audio/wav; codecs=1", "audio/x-wav", "audio/wave", "AUDIO/WAV"])
async def test_wav_types_with_parameters_are_accepted_and_sent_as_audio_wav(
    fake_transport: FakeTransport, content_type: str
) -> None:
    fake_transport.text = json.dumps({"text": "好"})
    await speech.transcribe(gateway(fake_transport), WAV, content_type)
    assert fake_transport.transcribe_calls[0]["mime_type"] == "audio/wav"


async def test_transport_receives_exactly_the_uploaded_bytes_and_a_traditional_chinese_prompt(
    fake_transport: FakeTransport,
) -> None:
    fake_transport.text = json.dumps({"text": "  預算何時審查 "})
    out = await speech.transcribe(gateway(fake_transport), WAV, "audio/wav")
    assert out.text == "預算何時審查" and out.cost_usd is None
    [call] = fake_transport.transcribe_calls
    assert call["audio_len"] == len(WAV) and fake_transport.transcribe_audio == [WAV]
    assert "繁體中文" in call["system"]
    async with async_session_factory() as db:
        [row] = list((await db.execute(select(LlmUsage))).scalars())
    assert (row.purpose, row.cost_usd) == ("transcription", None)


async def test_missing_text_field_is_bad_response(fake_transport: FakeTransport) -> None:
    fake_transport.text = "{}"
    with pytest.raises(LlmError) as caught:
        await speech.transcribe(gateway(fake_transport), WAV, "audio/wav")
    assert caught.value.code == "bad_response"
