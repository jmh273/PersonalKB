"""傳輸層:真正打 Gemini API 的一層(design D8)。**app 內唯一 import google.genai 的模組**。

閘道只依賴 `Transport` 協定;測試以 `tests/fakes/fake_transport.py` 取代。
傳輸層 MUST NOT 做分類或記錄:例外原樣往上拋,由閘道分類並寫用量紀錄。
🔴 測試守門:`tests/conftest.py` 把 `GeminiTransport._new_client` 換成丟 AssertionError,
測試中任何走到真用戶端的路徑都會立即失敗(見 `tests/unit/test_no_real_gemini.py`)。
"""

from dataclasses import dataclass
from typing import Any, Protocol

from google import genai
from google.genai import types

REQUEST_TIMEOUT_MS = 120_000


@dataclass
class TransportUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0


@dataclass
class TransportGenerate:
    text: str | None
    usage: TransportUsage


@dataclass
class TransportEmbed:
    vectors: list[list[float]]
    # 回應有提供 token 數時填入;None 代表回應沒有(閘道會改用 count_tokens)。
    input_tokens: int | None = None


class Transport(Protocol):
    async def generate(
        self,
        *,
        api_key: str,
        model: str,
        system: str,
        prompt: str,
        json_schema: dict[str, Any] | None,
    ) -> TransportGenerate: ...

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
    ) -> TransportGenerate: ...

    async def embed(
        self, *, api_key: str, model: str, texts: list[str], dims: int
    ) -> TransportEmbed: ...

    async def count_tokens(self, *, api_key: str, model: str, texts: list[str]) -> int: ...


def sdk_version() -> str:
    """SDK 的版本字串;打包版自測(`--self-test`)靠它確認 google.genai 在執行檔裡載得進來。"""
    return str(getattr(genai, "__version__", "unknown"))


def _int(value: int | None) -> int:
    return value or 0


class GeminiTransport:
    """google-genai SDK 實作。金鑰由 SDK 以 header 傳遞,不放 URL。"""

    def __init__(self) -> None:
        self._clients: dict[str, genai.Client] = {}

    def _new_client(self, api_key: str) -> genai.Client:
        return genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        )

    def _client(self, api_key: str) -> genai.Client:
        client = self._clients.get(api_key)
        if client is None:
            client = self._new_client(api_key)
            self._clients[api_key] = client
        return client

    async def generate(
        self,
        *,
        api_key: str,
        model: str,
        system: str,
        prompt: str,
        json_schema: dict[str, Any] | None,
    ) -> TransportGenerate:
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            response_mime_type="application/json" if json_schema is not None else None,
            response_json_schema=json_schema,
        )
        # 型別註記:裝了 Pillow 之後 google-genai 的 contents 聯集含 Image,list 不變型推不過
        contents: list[types.PartUnionDict] = [prompt]
        response = await self._client(api_key).aio.models.generate_content(
            model=model, contents=contents, config=config
        )
        return _generate_result(response)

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
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            response_mime_type="application/json" if json_schema is not None else None,
            response_json_schema=json_schema,
        )
        contents: list[types.PartUnionDict] = [prompt, types.Part.from_bytes(data=audio, mime_type=mime_type)]
        response = await self._client(api_key).aio.models.generate_content(
            model=model, contents=contents, config=config
        )
        return _generate_result(response)

    async def embed(
        self, *, api_key: str, model: str, texts: list[str], dims: int
    ) -> TransportEmbed:
        # 🔴 每段各包成一個 Content:一串純字串會被聚合成「一個」向量。
        contents = [types.Content(parts=[types.Part(text=t)]) for t in texts]
        config = types.EmbedContentConfig(output_dimensionality=dims)
        response = await self._client(api_key).aio.models.embed_content(
            model=model, contents=list(contents), config=config
        )
        vectors = [list(e.values or []) for e in (response.embeddings or [])]
        return TransportEmbed(vectors=vectors, input_tokens=_embed_input_tokens(response))

    async def count_tokens(self, *, api_key: str, model: str, texts: list[str]) -> int:
        contents: list[types.PartUnionDict] = list(texts)
        response = await self._client(api_key).aio.models.count_tokens(
            model=model, contents=contents
        )
        return _int(response.total_tokens)


def _generate_result(response: types.GenerateContentResponse) -> TransportGenerate:
    meta = response.usage_metadata
    usage = TransportUsage(
        input_tokens=_int(meta.prompt_token_count) if meta else 0,
        output_tokens=_int(meta.candidates_token_count) if meta else 0,
        # 🔴 思考 token 不含在 candidates_token_count 裡,但官方按輸出單價計費。
        thinking_tokens=_int(meta.thoughts_token_count) if meta else 0,
    )
    return TransportGenerate(text=response.text, usage=usage)


def _embed_input_tokens(response: types.EmbedContentResponse) -> int | None:
    """回應若有 token 數就取用;取不到回 None(閘道改用 count_tokens)。"""
    usage = response.usage_metadata
    if usage is not None:
        total = getattr(usage, "prompt_token_count", None) or getattr(
            usage, "total_token_count", None
        )
        if isinstance(total, int) and total > 0:
            return total
    return None
