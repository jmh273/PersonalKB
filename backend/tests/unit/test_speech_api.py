"""語音轉寫端點(假傳輸層,不打真 API)。"""

import json
import struct
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.config import settings
from app.database import async_session_factory
from app.models import Base
from app.services import speech
from app.version import runtime_path
from tests.fakes.fake_transport import FakeTransport

URL = "/api/v1/speech/transcribe"
KEY = "k" * 35 + "WXYZ"


def wav_header() -> bytes:
    """44 位元組的 PCM WAV 標頭(0 筆資料)+ 少量樣本。"""
    return (
        b"RIFF" + struct.pack("<I", 36) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
        + b"data" + struct.pack("<I", 0)
    )  # fmt: skip


SAMPLE = wav_header() + bytes(200)


@pytest.fixture(autouse=True)
async def _fresh(clean_db: None) -> None:
    return None


async def test_a_wav_upload_returns_text_and_unknown_cost(client: AsyncClient, fake_transport: FakeTransport) -> None:
    await client.put("/api/v1/settings/key", json={"key": KEY})
    fake_transport.text = json.dumps({"text": "預算何時審查"})
    response = await client.post(URL, content=SAMPLE, headers={"Content-Type": "audio/wav"})
    assert response.status_code == 200
    assert response.json() == {"text": "預算何時審查", "cost_usd": None}
    assert fake_transport.transcribe_audio == [SAMPLE]


async def test_wrong_type_is_415(client: AsyncClient, fake_transport: FakeTransport) -> None:
    response = await client.post(URL, content=SAMPLE, headers={"Content-Type": "text/plain"})
    assert response.status_code == 415 and response.json()["detail"] == "語音格式不支援"
    assert fake_transport.total_calls == 0


async def test_over_the_limit_is_413_without_calling_gemini(client: AsyncClient, fake_transport: FakeTransport) -> None:
    response = await client.post(
        URL, content=b"x" * (speech.MAX_AUDIO_BYTES + 1), headers={"Content-Type": "audio/wav"}
    )
    assert response.status_code == 413 and response.json()["detail"] == "錄音太長,請在 2 分鐘內"
    assert fake_transport.total_calls == 0


async def test_empty_body_is_422(client: AsyncClient, fake_transport: FakeTransport) -> None:
    response = await client.post(URL, content=b"", headers={"Content-Type": "audio/wav"})
    assert response.status_code == 422 and response.json()["detail"] == "沒有收到錄音"
    assert fake_transport.total_calls == 0


async def test_no_key_is_409_with_the_gateway_reason_and_no_call(client: AsyncClient, fake_transport: FakeTransport) -> None:
    response = await client.post(URL, content=SAMPLE, headers={"Content-Type": "audio/wav"})
    assert response.status_code == 409
    assert response.json()["detail"] == "尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。"
    assert fake_transport.total_calls == 0


async def test_quota_error_is_429_with_the_quota_reason(client: AsyncClient, fake_transport: FakeTransport) -> None:
    from tests.fakes.fake_transport import FakeApiError

    await client.put("/api/v1/settings/key", json={"key": KEY})
    fake_transport.generate_error = FakeApiError(429)
    response = await client.post(URL, content=SAMPLE, headers={"Content-Type": "audio/wav"})
    assert response.status_code == 429 and "額度" in response.json()["detail"]


def _files(root: Path, skip_prefix: str | None = None) -> set[str]:
    if not root.exists():
        return set()
    return {
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and not (skip_prefix and p.name.startswith(skip_prefix))
    }


async def _other_table_counts() -> dict[str, int]:
    async with async_session_factory() as db:
        return {
            table.name: (await db.execute(select(func.count()).select_from(table))).scalar_one()
            for table in Base.metadata.sorted_tables
            if table.name != "llm_usage"
        }


async def test_audio_is_never_written_to_disk_or_to_other_tables(
    client: AsyncClient, fake_transport: FakeTransport, kb_dir: Path
) -> None:
    """不落地守門:上傳前後資料目錄(資料庫所在目錄、資料目錄環境變數、知識庫目錄)的檔案清單相同。"""
    await client.put("/api/v1/settings/key", json={"key": KEY})
    db_file = Path(make_url(settings.DATABASE_URL).database or "")
    watched = [(db_file.parent, db_file.name), (runtime_path("."), None), (kb_dir, None)]
    kb_dir.mkdir(parents=True, exist_ok=True)
    runtime_path(".").mkdir(parents=True, exist_ok=True)  # 資料目錄先存在,「新增檔案」才有地方出現
    before = [_files(root, skip) for root, skip in watched]
    tables_before = await _other_table_counts()
    fake_transport.text = json.dumps({"text": "好"})
    response = await client.post(URL, content=SAMPLE, headers={"Content-Type": "audio/wav"})
    assert response.status_code == 200
    after = [_files(root, skip) for root, skip in watched]
    for root_before, root_after in zip(before, after, strict=True):
        assert root_after - root_before == set(), f"新增了檔案:{sorted(root_after - root_before)}"
    assert before == after
    assert await _other_table_counts() == tables_before
