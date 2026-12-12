"""Gemini 呼叫閘道(design D8)。所有 Gemini 呼叫都經過這裡。

先取金鑰(沒有或解不開就丟 LlmError,此時傳輸層完全沒被碰)、取模型與單價、呼叫傳輸層、
把例外分類、寫用量紀錄(成功失敗都寫)。services 不碰 HTTP;routers 把 LlmError 轉成 HTTP 狀態。
嵌入文字(含前綴)由呼叫端用 `embed_text` 組好,閘道原樣送出、不再加前綴。
"""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.errors import ErrorCode, LlmError, classify_exception
from app.llm.pricing import EMBEDDING_DIMS, PriceRow, compute_cost
from app.llm.transport import Transport, TransportGenerate, TransportUsage
from app.services import settings as settings_service
from app.services import usage as usage_service

EMBED_BATCH_SIZE = 100
# 連 count_tokens 都失敗時的估計:中文每字約 1 token(探索文件 §4.3 的推估,🟡 未量測),標 estimated。
ESTIMATED_TOKENS_PER_CHAR = 1.0

SessionFactory = Callable[[], AsyncSession]


@dataclass(frozen=True)
class CallUsage:
    model: str
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    cost_usd: float | None  # None = 單價不明


@dataclass(frozen=True)
class GenerateResult:
    data: dict[str, Any]
    usage: CallUsage


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    usage: CallUsage


def sum_costs(costs: list[float | None]) -> float | None:
    """本次費用:任何一筆單價不明就是 None(MUST NOT 當 0 加)。"""
    total = 0.0
    for cost in costs:
        if cost is None:
            return None
        total += cost
    return total


class LlmGateway:
    def __init__(self, transport: Transport, session_factory: SessionFactory) -> None:
        self._transport = transport
        self._session_factory = session_factory

    async def _prepare(self, kind: str) -> tuple[str, str, PriceRow | None]:
        """取金鑰、模型與單價。沒有金鑰 → no_key;解不開 → key_unreadable;此時傳輸層完全沒被碰。"""
        async with self._session_factory() as db:
            status, key = await settings_service.resolve_key(db)
            models = await settings_service.get_models(db)
        if status.state == "unreadable":
            raise LlmError("key_unreadable")
        if key is None:
            raise LlmError("no_key")
        model = models.text_model if kind == "text" else models.embedding_model
        return key, model, models.price_of(model)

    async def embedding_model(self) -> str:
        """目前設定的嵌入模型;不需要金鑰,也不呼叫傳輸層。"""
        async with self._session_factory() as db:
            return (await settings_service.get_models(db)).embedding_model

    async def _record(
        self,
        *,
        purpose: str,
        model: str,
        price: PriceRow | None,
        usage: TransportUsage,
        ok: bool,
        error_code: ErrorCode | None,
        estimated: bool,
        unknown_cost: bool = False,
    ) -> CallUsage:
        # unknown_cost:音訊輸入另有單價、單價表沒有這一欄,費用一律記未知(None),MUST NOT 以文字單價冒充。
        cost = (
            None
            if unknown_cost
            else compute_cost(price, usage.input_tokens, usage.output_tokens, usage.thinking_tokens)
        )
        async with self._session_factory() as db:
            await usage_service.record_usage(
                db,
                usage_service.UsageRecord(
                    purpose=purpose,
                    model=model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    thinking_tokens=usage.thinking_tokens,
                    price_input=price.input if price else None,
                    price_output=price.output if price else None,
                    cost_usd=cost,
                    ok=ok,
                    error_code=error_code,
                    estimated=estimated,
                ),
            )
        return CallUsage(
            model, usage.input_tokens, usage.output_tokens, usage.thinking_tokens, cost
        )

    async def _fail(
        self,
        purpose: str,
        model: str,
        price: PriceRow | None,
        exc: Exception,
        unknown_cost: bool = False,
    ) -> LlmError:
        """傳輸層失敗:token 未知,記 0 並標示估計;回傳分類後的錯誤讓呼叫端 raise。"""
        error = classify_exception(exc)
        await self._record(
            purpose=purpose,
            model=model,
            price=price,
            usage=TransportUsage(),
            ok=False,
            error_code=error.code,
            estimated=True,
            unknown_cost=unknown_cost,
        )
        return error

    # ---- 文字生成 ----

    async def generate_json(
        self, purpose: str, system: str, prompt: str, schema: dict[str, Any]
    ) -> GenerateResult:
        api_key, model, price = await self._prepare("text")
        try:
            response = await self._transport.generate(
                api_key=api_key, model=model, system=system, prompt=prompt, json_schema=schema
            )
        except AssertionError:
            raise  # 程式缺陷(例如測試守門)不是 Gemini 失敗,不歸類、不記用量
        except Exception as exc:  # noqa: BLE001 - SDK 例外種類多,一律分類
            raise await self._fail(purpose, model, price, exc) from None
        return await self._finish_json(purpose, model, price, response, unknown_cost=False)

    async def transcribe(
        self,
        purpose: str,
        system: str,
        prompt: str,
        audio: bytes,
        mime_type: str,
        schema: dict[str, Any],
    ) -> GenerateResult:
        """音訊轉文字(design D8):流程同 generate_json,但費用一律記未知(單價表沒有音訊輸入單價)。"""
        api_key, model, price = await self._prepare("text")
        try:
            response = await self._transport.transcribe(
                api_key=api_key,
                model=model,
                system=system,
                prompt=prompt,
                audio=audio,
                mime_type=mime_type,
                json_schema=schema,
            )
        except AssertionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise await self._fail(purpose, model, price, exc, unknown_cost=True) from None
        return await self._finish_json(purpose, model, price, response, unknown_cost=True)

    async def _finish_json(
        self,
        purpose: str,
        model: str,
        price: PriceRow | None,
        response: TransportGenerate,
        *,
        unknown_cost: bool,
    ) -> GenerateResult:
        data: dict[str, Any] | None = None
        bad: LlmError | None = None
        if not response.text or not response.text.strip():
            bad = LlmError("bad_response", "Gemini 沒有回傳文字內容,請再試一次。")
        else:
            try:
                parsed = json.loads(response.text)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                data = parsed
            else:
                bad = LlmError("bad_response", "Gemini 回傳的 JSON 無法解析,請再試一次。")
        # 回應格式不對時 token 仍已被計費,所以照實記錄(ok=False)。
        call_usage = await self._record(
            purpose=purpose,
            model=model,
            price=price,
            usage=response.usage,
            ok=bad is None,
            error_code=bad.code if bad else None,
            estimated=False,
            unknown_cost=unknown_cost,
        )
        if bad is not None:
            bad.cost_usd = call_usage.cost_usd
            raise bad
        assert data is not None
        return GenerateResult(data, call_usage)

    # ---- 向量 ----

    async def embed(self, purpose: str, texts: list[str]) -> EmbedResult:
        api_key, model, price = await self._prepare("embedding")
        vectors: list[list[float]] = []
        inputs = 0
        costs: list[float | None] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            got, usage = await self._embed_batch(purpose, api_key, model, price, batch)
            vectors.extend(got)
            inputs += usage.input_tokens
            costs.append(usage.cost_usd)
        return EmbedResult(vectors, CallUsage(model, inputs, 0, 0, sum_costs(costs)))

    async def _embed_batch(
        self, purpose: str, api_key: str, model: str, price: PriceRow | None, batch: list[str]
    ) -> tuple[list[list[float]], CallUsage]:
        try:
            response = await self._transport.embed(
                api_key=api_key, model=model, texts=batch, dims=EMBEDDING_DIMS
            )
        except AssertionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise await self._fail(purpose, model, price, exc) from None

        tokens, estimated = await self._embed_tokens(api_key, model, batch, response.input_tokens)
        bad = _check_vectors(response.vectors, len(batch), EMBEDDING_DIMS)
        call_usage = await self._record(
            purpose=purpose,
            model=model,
            price=price,
            usage=TransportUsage(input_tokens=tokens),
            ok=bad is None,
            error_code=bad.code if bad else None,
            estimated=estimated,
        )
        if bad is not None:
            bad.cost_usd = call_usage.cost_usd  # 回應格式不對時 token 仍已計費
            raise bad
        return [_normalize(v) for v in response.vectors], call_usage

    async def _embed_tokens(
        self, api_key: str, model: str, batch: list[str], from_response: int | None
    ) -> tuple[int, bool]:
        """回應有 token 數就用;否則 count_tokens(官方計數);再失敗以字元數估計並標示估計。"""
        if from_response is not None:
            return from_response, False
        try:
            return await self._transport.count_tokens(api_key=api_key, model=model, texts=batch), False
        except AssertionError:
            raise
        except Exception:  # noqa: BLE001 - 計數失敗不讓向量呼叫失敗
            chars = sum(len(t) for t in batch)
            return math.ceil(chars * ESTIMATED_TOKENS_PER_CHAR), True


def _check_vectors(vectors: list[list[float]], expected: int, dims: int) -> LlmError | None:
    if len(vectors) != expected:
        return LlmError("bad_response", "Gemini 回傳的向量數量與請求不符,請再試一次。")
    if any(len(v) != dims for v in vectors):
        return LlmError("bad_response", "Gemini 回傳的向量維度與請求不符,請再試一次。")
    return None


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        return vector
    return [x / norm for x in vector]
