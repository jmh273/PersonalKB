"""失敗分類(design D2、D8、D14)。訊息是給使用者看的中文,不含金鑰與原始例外文字。"""

import asyncio
from typing import Literal

import httpx

ErrorCode = Literal[
    "no_key", "key_unreadable", "invalid_key", "quota", "network", "server", "bad_response"
]

MESSAGES: dict[str, str] = {
    "no_key": "尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。",
    # 第七個代碼,只在取金鑰時出現,不是呼叫失敗。
    "key_unreadable": "已存的金鑰無法在這個 Windows 帳戶解開,請到「設定」頁重新輸入。",
    "invalid_key": "Gemini 金鑰無效或沒有權限,請到「設定」頁確認金鑰。",
    "quota": "Gemini 額度或速率已達上限,請稍後再試,或到 Google 帳戶確認額度。",
    "network": "連不上 Gemini,請檢查網路連線。",
    "server": "Gemini 服務端發生錯誤,請稍後再試。",
    "bad_response": "Gemini 回應的格式不符預期,請再試一次。",
}

# 🔴 錯誤碼 → HTTP 狀態(design D11):金鑰類 409、額度 429、網路與服務端 503、格式 502。
HTTP_STATUS: dict[str, int] = {
    "no_key": 409,
    "key_unreadable": 409,
    "invalid_key": 409,
    "quota": 429,
    "network": 503,
    "server": 503,
    "bad_response": 502,
}


class LlmError(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None) -> None:
        self.code: ErrorCode = code
        self.message = message or MESSAGES[code]
        # 回應格式不對時 token 仍已計費:閘道把實際費用放這裡(單價不明為 None),讓呼叫端彙總本次費用。
        self.cost_usd: float | None = None
        super().__init__(self.message)


def http_status_of(exc: BaseException) -> int | None:
    """google-genai 的 APIError 帶 `code`(HTTP 狀態碼)。"""
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def network_exception_types() -> tuple[type[BaseException], ...]:
    """辨識為網路錯誤的例外型別(連線、逾時)。"""
    return (httpx.TransportError, asyncio.TimeoutError, ConnectionError, TimeoutError)


def classify_exception(exc: BaseException) -> LlmError:
    """把傳輸層拋出的例外歸類。MUST NOT 把原始例外文字放進訊息(可能含金鑰)。"""
    if isinstance(exc, LlmError):
        return exc
    status = http_status_of(exc)
    if status is not None:
        if status == 429:
            return LlmError("quota")
        if status in (401, 403):
            return LlmError("invalid_key")
        # Gemini 對無效金鑰實際回 400「API key not valid」;只拿例外文字做判斷,不放進訊息。
        if status == 400 and "api key" in str(exc).lower():
            return LlmError("invalid_key")
        if status >= 500:
            return LlmError("server")
        if status == 404:
            return LlmError("bad_response", "找不到指定的模型,請確認模型名稱是否正確。")
        return LlmError("bad_response")
    if isinstance(exc, network_exception_types()):
        return LlmError("network")
    return LlmError("bad_response")
