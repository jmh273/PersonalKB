"""Gemini 呼叫的用量紀錄與彙總(design D7)。"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LlmUsage

PURPOSE_ANSWER = "answer"
PURPOSE_QUERY_EMBEDDING = "query_embedding"
PURPOSE_INDEX_EMBEDDING = "index_embedding"
PURPOSE_QUERY_REWRITE = "query_rewrite"
PURPOSE_TRANSCRIPTION = "transcription"


@dataclass(frozen=True)
class UsageRecord:
    purpose: str
    model: str
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    price_input: float | None
    price_output: float | None
    cost_usd: float | None
    ok: bool
    error_code: str | None
    estimated: bool


async def record_usage(db: AsyncSession, record: UsageRecord) -> None:
    db.add(
        LlmUsage(
            purpose=record.purpose,
            model=record.model,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            thinking_tokens=record.thinking_tokens,
            price_input=record.price_input,
            price_output=record.price_output,
            cost_usd=record.cost_usd,
            ok=record.ok,
            error_code=record.error_code,
            estimated=record.estimated,
        )
    )
    await db.commit()


@dataclass
class UsageGroup:
    key: str
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    # 已知費用的合計;這組全部未知(或沒有任何呼叫)為 None,MUST NOT 當 0。
    cost_usd: float | None = None
    unknown_cost_calls: int = 0


@dataclass(frozen=True)
class UsageSummary:
    by_purpose: list[UsageGroup]
    by_model: list[UsageGroup]
    total: UsageGroup


def _add(group: UsageGroup, row: LlmUsage) -> None:
    group.calls += 1
    group.failures += 0 if row.ok else 1
    group.input_tokens += row.input_tokens
    group.output_tokens += row.output_tokens
    group.thinking_tokens += row.thinking_tokens
    if row.cost_usd is None:
        group.unknown_cost_calls += 1
    else:
        group.cost_usd = (group.cost_usd or 0.0) + row.cost_usd


async def summarize(db: AsyncSession) -> UsageSummary:
    """依用途、依模型與總計。費用未知的紀錄不以 0 計入,只計入 unknown_cost_calls。"""
    rows = list((await db.execute(select(LlmUsage).order_by(LlmUsage.id))).scalars())
    purposes: dict[str, UsageGroup] = {}
    models: dict[str, UsageGroup] = {}
    total = UsageGroup("total")
    for row in rows:
        _add(purposes.setdefault(row.purpose, UsageGroup(row.purpose)), row)
        _add(models.setdefault(row.model, UsageGroup(row.model)), row)
        _add(total, row)
    return UsageSummary(list(purposes.values()), list(models.values()), total)
