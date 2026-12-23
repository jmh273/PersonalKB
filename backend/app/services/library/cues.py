"""潤稿 SRT → 逐句資料:字幕端點與頁次連結共用,兩邊的句子序號才會一致(page-links D5)。"""

import asyncio
from pathlib import Path

from app.services.library import transcripts


def parse_cues(data: bytes) -> list[transcripts.Cue] | None:
    """SRT 可解析且各區塊開始時間不遞減 → 逐句資料;否則 None。"""
    try:
        parsed = transcripts.parse_srt(transcripts.decode_text(data))
    except transcripts.TranscriptError:
        return None
    if parsed and transcripts.starts_non_decreasing([c.start_ms for c in parsed]):
        return parsed
    return None


async def read_cues(path: Path) -> list[transcripts.Cue] | None:
    return parse_cues(await asyncio.to_thread(path.read_bytes))
