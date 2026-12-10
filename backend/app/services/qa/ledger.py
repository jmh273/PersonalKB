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
    # 文件位置(錄音為預設值 None):PDF 頁碼、docx/md 標題路徑、txt/md 行號範圍。
    kind: str = "recording"
    doc_type: str | None = None
    page: int | None = None
    heading_path: list[str] | None = None
    line_from: int | None = None
    line_to: int | None = None


def format_ms(ms: int) -> str:
    seconds = ms // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_lines(line_from: int, line_to: int) -> str:
    return f"第 {line_from} 行" if line_from == line_to else f"第 {line_from}–{line_to} 行"


def location_text(entry: LedgerEntry) -> str | None:
    """文件段落的位置文字:PDF「第 N 頁」;docx「章節:A > B」(路徑空則省略);txt「第 a–b 行」;md「章節:A > B,第 a–b 行」。"""
    if entry.kind != "document":
        return None
    parts: list[str] = []
    if entry.doc_type == "pdf" and entry.page is not None:
        parts.append(f"第 {entry.page} 頁")
    if entry.doc_type in ("docx", "md") and entry.heading_path:
        parts.append("章節:" + " > ".join(entry.heading_path))
    if entry.doc_type in ("txt", "md") and entry.line_from is not None and entry.line_to is not None:
        parts.append(format_lines(entry.line_from, entry.line_to))
    return ",".join(parts) or None


def build_prompt(question: str, entries: Sequence[LedgerEntry]) -> str:
    blocks: list[str] = []
    for entry in entries:
        head = f"[S{entry.code}] 項目:{entry.title}|分類:{entry.category_name}"
        if entry.timed and entry.start_ms is not None:
            head += f"|時間:{format_ms(entry.start_ms)}"
        location = location_text(entry)
        if location is not None:
            head += f"|位置:{location}"
        blocks.append(f"{head}\n{entry.text}")
    return "問題:" + question + "\n\n依據帳:\n\n" + "\n\n".join(blocks)
