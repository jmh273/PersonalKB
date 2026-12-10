"""依據帳、提示詞與 JSON schema(純函式,design D9)。"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

SYSTEM_PROMPT = (
    "你是個人知識庫的問答助手。只根據「依據帳」裡的段落回答問題,不要使用依據帳以外的知識。\n"
    "每個論點後面用方括號標出處代號,例如 [S1];同一個論點有多個出處時寫成 [S1][S3]。"
    "不得引用依據帳以外的代號。\n"
    "如果依據帳的內容不足以回答問題,found 設為 false、answer 留空,表示知識庫裡找不到相關內容。\n"
    "回答一律使用繁體中文(台灣用語),直接回答,不要複述問題。"
)

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "answer": {"type": "string"},
    },
    "required": ["found", "answer"],
}


@dataclass(frozen=True)
class LedgerEntry:
    """依據帳的一筆;代號 S{n} 的 n 是它在帳中的名次(從 1 起)。"""

    code: int
    segment_id: int
    item_id: int
    title: str
    category_name: str
    timed: bool
    start_ms: int | None
    end_ms: int | None
    text: str


def format_ms(ms: int) -> str:
    seconds = ms // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def build_prompt(question: str, entries: Sequence[LedgerEntry]) -> str:
    blocks: list[str] = []
    for entry in entries:
        head = f"[S{entry.code}] 項目:{entry.title}|分類:{entry.category_name}"
        if entry.timed and entry.start_ms is not None:
            head += f"|時間:{format_ms(entry.start_ms)}"
        blocks.append(f"{head}\n{entry.text}")
    return "問題:" + question + "\n\n依據帳:\n\n" + "\n\n".join(blocks)
