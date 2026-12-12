"""假傳輸層(design D8):測試一律用它,不打真 Gemini API。放在 tests/ 而不是 app:產品程式裡不留假實作。

可設定回應文字、usage、向量(可依文字決定,讓向量路排名可控)、要丟的例外;記錄每次呼叫的參數,
測試據以斷言「送了什麼給 Gemini」。
"""

import asyncio
import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.llm.transport import TransportEmbed, TransportGenerate, TransportUsage


class FakeApiError(Exception):
    """模擬 google-genai 的 APIError:帶 HTTP 狀態碼 `code`。"""

    def __init__(self, code: int, message: str = "fake api error") -> None:
        self.code = code
        super().__init__(message)


def hash_vector(text: str, dims: int) -> list[float]:
    """依文字決定的偽隨機向量(同文字同向量、不同文字不同向量),用來檢查「向量列逐值相同」。"""
    seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
    return [float(x) for x in np.random.default_rng(seed).standard_normal(dims)]


def keyword_vector(keywords: list[str]) -> Callable[[str, int], list[float]]:
    """第 i 個關鍵字出現在文字裡 → 第 i 軸為 1;沒有任何關鍵字 → 只有最後一軸有小值(避免零向量)。"""

    def build(text: str, dims: int) -> list[float]:
        vector = [0.0] * dims
        for index, word in enumerate(keywords):
            if word in text:
                vector[index] = 1.0
        if not any(vector):
            vector[dims - 1] = 0.1
        return vector

    return build


@dataclass
class FakeTransport:
    text: str | None = '{"found": true, "answer": "ok[S1]"}'
    generate_handler: Callable[[dict[str, Any]], str | None] | None = None
    usage: TransportUsage = field(default_factory=TransportUsage)
    embed_input_tokens: int | None = None
    count_tokens_value: int = 7
    error: BaseException | None = None  # 所有呼叫都丟
    generate_error: BaseException | None = None
    embed_errors: list[BaseException | None] = field(default_factory=list)  # 每次 embed 依序消耗
    count_error: BaseException | None = None
    dims_override: int | None = None
    vector_count_delta: int = 0
    vector_fn: Callable[[str, int], list[float]] | None = None
    embed_gate: asyncio.Event | None = None  # 設了就卡在 embed 直到被 set
    generate_calls: list[dict[str, Any]] = field(default_factory=list)
    embed_calls: list[dict[str, Any]] = field(default_factory=list)
    count_calls: list[list[str]] = field(default_factory=list)
    transcribe_calls: list[dict[str, Any]] = field(default_factory=list)
    transcribe_audio: list[bytes] = field(default_factory=list)  # 收到的原始位元組(斷言「傳輸層收到的與上傳的一致」)

    @property
    def total_calls(self) -> int:
        return (
            len(self.generate_calls)
            + len(self.embed_calls)
            + len(self.count_calls)
            + len(self.transcribe_calls)
        )

    @property
    def embedded_texts(self) -> list[str]:
        return [text for call in self.embed_calls for text in call["texts"]]

    async def generate(
        self,
        *,
        api_key: str,
        model: str,
        system: str,
        prompt: str,
        json_schema: dict[str, Any] | None,
    ) -> TransportGenerate:
        call = {"api_key": api_key, "model": model, "system": system, "prompt": prompt}
        self.generate_calls.append(call)
        if self.error is not None:
            raise self.error
        if self.generate_error is not None:
            raise self.generate_error
        text = self.generate_handler(call) if self.generate_handler else self.text
        return TransportGenerate(text=text, usage=self.usage)

    async def transcribe(
        self,
        *,
        api_key: str,
        model: str,
        system: str,
        prompt: str,
        audio: bytes,
        mime_type: str,
        json_schema: dict[str, Any] | None,
    ) -> TransportGenerate:
        self.transcribe_calls.append(
            {
                "api_key": api_key,
                "model": model,
                "system": system,
                "prompt": prompt,
                "audio_len": len(audio),
                "mime_type": mime_type,
            }
        )
        self.transcribe_audio.append(audio)
        if self.error is not None:
            raise self.error
        if self.generate_error is not None:
            raise self.generate_error
        return TransportGenerate(text=self.text, usage=self.usage)

    async def embed(
        self, *, api_key: str, model: str, texts: list[str], dims: int
    ) -> TransportEmbed:
        self.embed_calls.append({"api_key": api_key, "model": model, "texts": list(texts), "dims": dims})
        if self.embed_gate is not None:
            await self.embed_gate.wait()
        if self.error is not None:
            raise self.error
        if self.embed_errors:
            planned = self.embed_errors.pop(0)
            if planned is not None:
                raise planned
        size = self.dims_override or dims
        count = max(0, len(texts) + self.vector_count_delta)
        if self.vector_fn is not None:
            vectors = [self.vector_fn(texts[i % len(texts)], size) for i in range(count)]
        else:
            vectors = [[3.0, 4.0] + [0.0] * (size - 2) for _ in range(count)]
        return TransportEmbed(vectors=vectors, input_tokens=self.embed_input_tokens)

    async def count_tokens(self, *, api_key: str, model: str, texts: list[str]) -> int:
        self.count_calls.append(list(texts))
        if self.count_error is not None:
            raise self.count_error
        return self.count_tokens_value
