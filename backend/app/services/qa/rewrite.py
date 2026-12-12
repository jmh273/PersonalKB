"""接續提問的問題改寫(design D3)。

把最新問題連同最近幾輪問答交給 Gemini,改寫成不需要前文就能理解的完整問題。前文只進這裡,
MUST NOT 進回答生成的提示。常數是起點(🟡 未量測,用真實對話調)。
格式不符(`bad_response`、缺欄位、空白、超長)退回原問題並標 `fallback`;其他 `LlmError` 原樣往上拋。
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.llm.errors import LlmError
from app.llm.gateway import LlmGateway
from app.services import usage as usage_service

HISTORY_TURNS = 3
HISTORY_ANSWER_CHARS = 500
REWRITE_MAX_CHARS = 500

NOT_FOUND_PLACEHOLDER = "(知識庫裡找不到相關內容)"
BLOCKED_PLACEHOLDER = "(沒有回答)"

REWRITE_SYSTEM = (
    "你是問題改寫助手。使用者正在對個人知識庫連續提問。"
    "請把「最新問題」改寫成不需要前文就能理解的完整問題:補上代名詞與省略的主詞。\n"
    "不要回答問題,不要加入前文沒有提到的事實;最新問題已經完整時,原樣輸出。\n"
    "只輸出 JSON,欄位 standalone_question 是改寫後的問題,一律使用繁體中文(台灣用語)。"
)

REWRITE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"standalone_question": {"type": "string"}},
    "required": ["standalone_question"],
}

_CODE = re.compile(r"\[S\d+\]")


class HistoryTurn(Protocol):
    question: str
    standalone_question: str | None
    status: str
    answer: str | None


@dataclass(frozen=True)
class RewriteOutcome:
    query: str  # 檢索用問題
    standalone: str | None  # 改寫後的問題;退路時為 None
    fallback: bool
    cost_usd: float | None


def strip_codes(answer: str) -> str:
    return _CODE.sub("", answer)


def _answer_text(turn: HistoryTurn) -> str:
    if turn.status == "answered":
        text = strip_codes(turn.answer or "")
        return text if len(text) <= HISTORY_ANSWER_CHARS else text[:HISTORY_ANSWER_CHARS] + "…"
    if turn.status == "not_found":
        return NOT_FOUND_PLACEHOLDER
    return BLOCKED_PLACEHOLDER


def history_block(turns: Sequence[HistoryTurn]) -> str:
    return "\n\n".join(
        f"問題:{turn.standalone_question or turn.question}\n回答:{_answer_text(turn)}"
        for turn in turns
    )


def build_rewrite_prompt(history: Sequence[HistoryTurn], question: str) -> str:
    return f"前文:\n{history_block(history)}\n\n最新問題:{question}"


async def rewrite(
    gateway: LlmGateway, history: Sequence[HistoryTurn], question: str
) -> RewriteOutcome:
    try:
        generated = await gateway.generate_json(
            usage_service.PURPOSE_QUERY_REWRITE,
            REWRITE_SYSTEM,
            build_rewrite_prompt(history, question),
            REWRITE_SCHEMA,
        )
    except LlmError as exc:
        if exc.code == "bad_response":
            return RewriteOutcome(question, None, True, exc.cost_usd)
        raise
    value = generated.data.get("standalone_question")
    standalone = value.strip() if isinstance(value, str) else ""
    if not standalone or len(standalone) > REWRITE_MAX_CHARS:
        return RewriteOutcome(question, None, True, generated.usage.cost_usd)
    return RewriteOutcome(standalone, standalone, False, generated.usage.cost_usd)
