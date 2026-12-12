"""出處對應與播放時間(design D4、D5)。讀取時才對應,不在匯入時寫死;讀檔只用唯讀。

對應:對本分類目前的項目(依 id 由小到大)分三層比對來源檔名(不分大小寫),同一層多筆符合取 id 最小者:
1. 錄音:`source_prefix + ".polished.txt"`;2. 文件:`source_prefix`;
3. 知識庫內的檔名:錄音 `title + ".polished.txt"`、文件 `title + 副檔名`。
行號以 CRLF、CR、LF 分行(只認這三種)、從 1 起算、空行也算一行。
"""

import asyncio
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Item
from app.services.graph.format import ConceptGraph, GraphRef
from app.services.library import layout, transcripts
from app.services.library.errors import NotFoundError
from app.services.library.roles import (
    ROLE_POLISHED_SRT,
    ROLE_POLISHED_TXT,
    ROLE_SUFFIX,
    doc_role_of,
)

_LINE_BREAK = re.compile(r"\r\n|\r|\n")
POLISHED_TXT_SUFFIX = ROLE_SUFFIX[ROLE_POLISHED_TXT]
_BLANK = -1  # 空行
_NO_CUE = -2  # 非空行但字幕沒有對應的區塊


@dataclass(frozen=True)
class SourceMatch:
    source_id: str
    item_id: int | None
    item_title: str | None
    kind: str | None
    doc_type: str | None
    timed: bool
    stale: bool


@dataclass(frozen=True)
class UnmatchedStats:
    concepts: int
    relations: int
    files: list[str]


@dataclass
class Resolution:
    matches: dict[str, SourceMatch]
    unmatched: UnmatchedStats
    # 錄音項目 id → 每一行的字幕開始毫秒(_BLANK:空行、_NO_CUE:沒有對應區塊);只含 timed 且讀得到檔的錄音。
    line_starts: dict[int, list[int]] = field(default_factory=dict)

    def start_ms(self, ref: GraphRef) -> int | None:
        """定位行(沒有則起始行)起、範圍內第一個非空行對應的字幕開始時間;對不上時間就是 None(不硬配)。"""
        match = self.matches.get(ref.source)
        if match is None or match.item_id is None or not match.timed:
            return None
        starts = self.line_starts.get(match.item_id)
        if starts is None:
            return None
        first = ref.anchor_line if ref.anchor_line is not None else ref.line_from
        for number in range(first, min(ref.line_to, len(starts)) + 1):
            value = starts[number - 1]
            if value == _BLANK:
                continue
            return value if value >= 0 else None
        return None


def _match_one(file: str, items: list[Item]) -> Item | None:
    wanted = file.casefold()
    tiers = (
        lambda i: i.kind == "recording" and i.source_prefix is not None and (i.source_prefix + POLISHED_TXT_SUFFIX).casefold() == wanted,
        lambda i: i.kind == "document" and i.source_prefix is not None and i.source_prefix.casefold() == wanted,
        lambda i: _kb_file_name(i).casefold() == wanted,
    )
    for tier in tiers:
        for item in items:
            if tier(item):
                return item
    return None


def _kb_file_name(item: Item) -> str:
    if item.kind == "recording":
        return item.title + POLISHED_TXT_SUFFIX
    return item.title + ("." + item.doc_type if item.doc_type else "")


def _stored_sha(item: Item) -> str | None:
    role = ROLE_POLISHED_TXT if item.kind == "recording" else (doc_role_of(item.doc_type) if item.doc_type else None)
    for file in item.files:
        if file.role == role:
            return file.sha256
    return None


def _split_lines(text: str) -> list[str]:
    return _LINE_BREAK.split(text)


def build_line_starts(txt: str, cues: list[transcripts.Cue]) -> list[int]:
    """每一行(CRLF/CR/LF 分行)的字幕開始毫秒:非空行依序對應第 k 個字幕區塊。"""
    out: list[int] = []
    k = 0
    for line in _split_lines(txt):
        if not line.strip():
            out.append(_BLANK)
            continue
        out.append(cues[k].start_ms if k < len(cues) else _NO_CUE)
        k += 1
    return out


def _read_line_starts(category_name: str, item: Item) -> list[int] | None:
    """讀潤稿 TXT 與 SRT(唯讀);讀不到、無法解碼或無法解析 → None。"""
    try:
        txt_path = layout.item_file_path(category_name, item.title, ROLE_POLISHED_TXT)
        srt_path = layout.item_file_path(category_name, item.title, ROLE_POLISHED_SRT)
        txt = transcripts.decode_text(txt_path.read_bytes())
        cues = transcripts.parse_srt(transcripts.decode_text(srt_path.read_bytes()))
    except (OSError, transcripts.TranscriptError):
        return None
    return build_line_starts(txt, cues)


def _stats(graph: ConceptGraph, matches: dict[str, SourceMatch]) -> UnmatchedStats:
    def broken(refs: list[GraphRef]) -> bool:
        return any(matches[ref.source].item_id is None for ref in refs)

    files = sorted({s.file for s in graph.sources if matches[s.id].item_id is None})
    return UnmatchedStats(
        concepts=sum(1 for c in graph.concepts if broken(c.refs)),
        relations=sum(1 for r in graph.relations if broken(r.refs)),
        files=files,
    )


async def resolve_graph(db: AsyncSession, category_id: int, graph: ConceptGraph, *, with_times: bool = True) -> Resolution:
    category = await db.get(Category, category_id)
    if category is None:
        raise NotFoundError("找不到這個分類")
    items = list((await db.execute(select(Item).where(Item.category_id == category_id).order_by(Item.id))).scalars())
    matches: dict[str, SourceMatch] = {}
    matched_items: dict[int, Item] = {}
    for source in graph.sources:
        item = _match_one(source.file, items)
        if item is None:
            matches[source.id] = SourceMatch(source.id, None, None, None, None, False, False)
            continue
        stored = _stored_sha(item)
        stale = source.sha256 is not None and stored is not None and source.sha256.casefold() != stored.casefold()
        matches[source.id] = SourceMatch(source.id, item.id, item.title, item.kind, item.doc_type, item.timed, stale)
        matched_items[item.id] = item
    resolution = Resolution(matches=matches, unmatched=_stats(graph, matches))
    if with_times:
        for item_id, item in matched_items.items():
            if not item.timed or item.kind != "recording" or item_id in resolution.line_starts:
                continue
            starts = await asyncio.to_thread(_read_line_starts, category.name, item)
            if starts is not None:
                resolution.line_starts[item_id] = starts
    return resolution
