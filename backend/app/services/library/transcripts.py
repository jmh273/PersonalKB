"""潤稿 TXT 與 SRT 的解碼、解析與對齊判定(純函式)。"""

import re
from collections.abc import Sequence
from typing import NamedTuple


class TranscriptError(ValueError):
    """文字無法解碼或 SRT 無法解析;訊息是給使用者看的原因。"""


class Cue(NamedTuple):
    start_ms: int
    end_ms: int
    text: str


_TIME_LINE = re.compile(
    r"^\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)
_BLOCK_SPLIT = re.compile(r"\n(?:[ \t]*\n)+")


def decode_text(data: bytes) -> str:
    """UTF-8(有無 BOM)→ 有 BOM 的 UTF-16 → Big5(cp950),全部嚴格模式;含 NUL 視為該編碼失敗。"""
    attempts: list[str] = ["utf-8-sig"]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        attempts.append("utf-16")
    attempts.append("cp950")
    for encoding in attempts:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            continue
        return text
    raise TranscriptError("文字編碼無法辨識")


def parse_txt(text: str) -> list[str]:
    """去頭尾空白後的非空行。"""
    return [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip()]


def _to_ms(hours: str, minutes: str, seconds: str, millis: str) -> int:
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis.ljust(3, "0"))


def parse_srt(text: str) -> list[Cue]:
    """解析 SRT;任一區塊沒有合法時間行就丟 TranscriptError。文字為空的區塊略過。"""
    normalized = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    cues: list[Cue] = []
    if not normalized.strip():
        return cues
    for index, block in enumerate(_BLOCK_SPLIT.split(normalized), start=1):
        lines = block.split("\n")
        position = 1 if len(lines) > 1 and lines[0].strip().isdigit() else 0
        match = _TIME_LINE.match(lines[position])
        if match is None:
            raise TranscriptError(f"SRT 第 {index} 個區塊沒有合法的時間行")
        start = _to_ms(*match.group(1, 2, 3, 4))
        end = _to_ms(*match.group(5, 6, 7, 8))
        if end < start:
            end = start
        body = " ".join(line.strip() for line in lines[position + 1 :] if line.strip())
        if body:
            cues.append(Cue(start, end, body))
    return cues


def align(txt_lines: Sequence[str], cues: Sequence[Cue] | None) -> bool:
    """TXT 的非空行與 SRT 各區塊文字行數相同、逐行相同才算對齊。"""
    if cues is None:
        return False
    return len(txt_lines) == len(cues) and all(line == cue.text for line, cue in zip(txt_lines, cues, strict=True))


def starts_non_decreasing(starts: Sequence[int]) -> bool:
    return all(earlier <= later for earlier, later in zip(starts, starts[1:], strict=False))
