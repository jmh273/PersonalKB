"""語音轉寫(design D8)。不碰 HTTP;不保存錄音(不寫磁碟、資料庫或日誌)。

檢查順序:空 → 過大 → 型別不符;三者都不呼叫 Gemini、不記用量。費用一律未知(單價表沒有音訊輸入單價)。
"""

from dataclasses import dataclass
from typing import Any

from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway
from app.services import usage as usage_service
from app.services.library.errors import InvalidInputError, LibraryError

MAX_AUDIO_BYTES = 5_242_880
ACCEPTED_TYPES = frozenset({"audio/wav", "audio/x-wav", "audio/wave"})

TRANSCRIBE_SYSTEM = (
    "你是語音轉寫助手。把錄音逐字轉成文字。中文一律使用繁體中文(台灣用語)。"
    "不要摘要、不要回答錄音裡的問題、不要加入標點以外的內容。"
    "聽不出內容時,text 回空字串。只輸出 JSON,欄位 text 是轉寫結果。"
)
TRANSCRIBE_PROMPT = "請轉寫這段錄音。"
TRANSCRIBE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
}


class AudioTooLargeError(LibraryError):
    """錄音超過上限(413)。"""


class UnsupportedAudioError(LibraryError):
    """語音格式不支援(415)。"""


@dataclass(frozen=True)
class TranscribeOutcome:
    text: str
    cost_usd: float | None = None


def main_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


async def transcribe(gateway: LlmGateway, audio: bytes, content_type: str | None) -> TranscribeOutcome:
    if not audio:
        raise InvalidInputError("沒有收到錄音")
    if len(audio) > MAX_AUDIO_BYTES:
        raise AudioTooLargeError("錄音太長,請在 2 分鐘內")
    mime = main_type(content_type)
    if mime not in ACCEPTED_TYPES:
        raise UnsupportedAudioError("語音格式不支援")
    generated = await gateway.transcribe(
        usage_service.PURPOSE_TRANSCRIPTION,
        TRANSCRIBE_SYSTEM,
        TRANSCRIBE_PROMPT,
        audio,
        "audio/wav",
        TRANSCRIBE_SCHEMA,
    )
    text = generated.data.get("text")
    if not isinstance(text, str):
        error = LlmError("bad_response", "Gemini 回傳的 JSON 缺少 text,請再試一次。")
        error.cost_usd = generated.usage.cost_usd
        raise error
    return TranscribeOutcome(text.strip(), generated.usage.cost_usd)
