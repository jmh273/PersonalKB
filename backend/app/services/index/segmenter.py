"""錄音的切段(純函式,design D3):句子 → 段落。不碰資料庫與檔案。

🔴 兩個常數是探索文件 §4.1「約 400～600 字、重疊 1～2 句」的起點,**未量測**。
改任一個數字 MUST 同時把 `SEGMENTER` 的版本加一,讓既有項目顯示索引過期、需要重算。

演算法(「達到目標就停」,不是「不超過上限」):從第 `start` 句起逐句加入,直到累計字數
達到 `target_chars` 或沒有下一句;超長單句自成一段、永不切斷。下一段從上一段末句往回
`overlap` 句開始,但首句必須晚於上一段的首句,確保一定往前推進。字數是句子文字的字元數,
不含連接用的換行。階段 4 的切段器輸出同一個 `SegmentDraft`(位置欄位已齊備)。
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from app.services.library.transcripts import parse_txt, starts_non_decreasing

TARGET_CHARS = 500
OVERLAP_SENTENCES = 1
SEGMENTER = "recording/1"


class Sentence(NamedTuple):
    text: str
    start_ms: int | None
    end_ms: int | None


@dataclass(frozen=True)
class SegmentDraft:
    """一個段落的草稿,欄位與 `segments` 表一一對應(design D1)。"""

    seq: int
    text: str
    sentence_from: int | None = None
    sentence_to: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    page: int | None = None
    heading_path: list[str] | None = field(default=None)
    line_from: int | None = None
    line_to: int | None = None


def sentences_from_transcript(
    txt_text: str, cues: Sequence[tuple[int, int]] | None, timed: bool
) -> list[Sentence]:
    """潤稿 TXT 的非空行(去頭尾空白,序號 0 起)。

    `timed` 為真、`cues` 的筆數與句數相同且開始時間不遞減時,第 i 句帶第 i 個 cue 的
    (開始, 結束);否則全部不帶時間。
    """
    lines = parse_txt(txt_text.lstrip("﻿"))
    use_time = (
        timed
        and cues is not None
        and len(cues) == len(lines)
        and starts_non_decreasing([start for start, _end in cues])
    )
    if use_time and cues is not None:
        return [Sentence(line, start, end) for line, (start, end) in zip(lines, cues, strict=True)]
    return [Sentence(line, None, None) for line in lines]


def segment(sentences: Sequence[Sentence], target_chars: int, overlap: int) -> list[SegmentDraft]:
    drafts: list[SegmentDraft] = []
    start = 0
    while start < len(sentences):
        end = start
        length = len(sentences[start].text)
        while length < target_chars and end + 1 < len(sentences):
            end += 1
            length += len(sentences[end].text)
        first, last = sentences[start], sentences[end]
        drafts.append(
            SegmentDraft(
                seq=len(drafts),
                text="\n".join(s.text for s in sentences[start : end + 1]),
                sentence_from=start,
                sentence_to=end,
                start_ms=first.start_ms,
                end_ms=last.end_ms,
            )
        )
        if end == len(sentences) - 1:
            break
        start = max(end + 1 - overlap, start + 1)
    return drafts
