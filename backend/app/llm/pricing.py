"""模型與單價的預設值、費用計算與查價過期判定(design D7)。

預設單價(美元/百萬 token)來源:主 session 2026-12-10 查證。
- `gemini-3.5-flash` 標準層:輸入 1.50、輸出 9.00(含思考 token)
  https://ai.google.dev/gemini-api/docs/pricing 、 https://cloud.google.com/model-garden/pricing
- `gemini-embedding-2` 文字輸入 0.20(Google Cloud 線上價;開發者頁只確認批次 0.10)
單價會過時:查價日期距今超過 180 天的列由 API 標示需要重查。
"""

from dataclasses import dataclass
from datetime import date

DEFAULT_TEXT_MODEL = "gemini-3.5-flash"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMS = 768
STALE_AFTER_DAYS = 180


@dataclass(frozen=True)
class PriceRow:
    model: str
    input: float | None
    output: float | None
    checked_on: str  # YYYY-MM-DD


DEFAULT_PRICES: list[PriceRow] = [
    PriceRow(DEFAULT_TEXT_MODEL, 1.50, 9.00, "2026-12-10"),
    PriceRow(DEFAULT_EMBEDDING_MODEL, 0.20, None, "2026-12-10"),
]


def compute_cost(
    price: PriceRow | None, input_tokens: int, output_tokens: int, thinking_tokens: int
) -> float | None:
    """費用 = (輸入 × 輸入單價 + (輸出 + 思考) × 輸出單價) / 1e6。

    單價不明回 None(MUST NOT 回 0):沒有這個模型的列;有輸入 token 卻沒有輸入單價;
    有輸出或思考 token 卻沒有輸出單價。沒用到的那一項單價不明不影響結果。
    """
    if price is None:
        return None
    total = 0.0
    if input_tokens > 0:
        if price.input is None:
            return None
        total += input_tokens * price.input
    billed_output = output_tokens + thinking_tokens
    if billed_output > 0:
        if price.output is None:
            return None
        total += billed_output * price.output
    return total / 1_000_000


def is_stale(checked_on: str, today: date) -> bool:
    return (today - date.fromisoformat(checked_on)).days > STALE_AFTER_DAYS
