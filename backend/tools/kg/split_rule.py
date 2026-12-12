"""切分規則(純函式)。

與 kg-split.py 同一規則:以 ``str.splitlines(keepends=True)`` 分行、逐行累積,
加入下一行會超過上限且目前段非空時就切段;長度以字元數計。kg-split.py 用
``read_text`` 讀檔(通用換行,``\\r\\n``、``\\r`` 都變成一個 ``\\n``),所以字數也
不計 CRLF 的 ``\\r``(``normalize_newlines``);段的位置與行號仍照原文(含 ``\\r``)。
行號則依產品的定義(設計 D5):只認 ``\\r\\n``、``\\r``、``\\n``,從 1 起算。
"""

import re
from bisect import bisect_right
from dataclasses import dataclass

DEFAULT_LIMIT = 10000

_BREAK = re.compile(r"\r\n|\r|\n")


@dataclass(frozen=True)
class Segment:
    index: int  # 從 1 起算
    text: str
    start: int  # 字元位置(含)
    end: int  # 字元位置(不含)
    line_from: int
    line_to: int


def normalize_newlines(text: str) -> str:
    """read_text 的通用換行:\\r\\n、\\r 都變成 \\n。"""
    return _BREAK.sub("\n", text)


def product_lines(text: str) -> list[str]:
    """以 CRLF/CR/LF 分行(不含換行字元);行號 = 索引 + 1。"""
    return _BREAK.split(text)


def _split_chunks(text: str, limit: int) -> list[str]:
    chunks: list[str] = []
    cur = ""
    cur_len = 0  # 以 read_text 語意計的字數(CRLF 算一字)
    for ln in text.splitlines(keepends=True):
        ln_len = len(ln) - 1 if ln.endswith("\r\n") else len(ln)
        if cur_len + ln_len > limit and cur:
            chunks.append(cur)
            cur = ""
            cur_len = 0
        cur += ln
        cur_len += ln_len
    if cur:
        chunks.append(cur)
    return chunks


def split_text(text: str, limit: int = DEFAULT_LIMIT) -> list[Segment]:
    """切成段;每段帶起訖字元位置與(產品定義的)起訖行號。"""
    break_ends = [m.end() for m in _BREAK.finditer(text)]
    segments: list[Segment] = []
    pos = 0
    for i, chunk in enumerate(_split_chunks(text, limit), 1):
        end = pos + len(chunk)
        segments.append(
            Segment(
                index=i,
                text=chunk,
                start=pos,
                end=end,
                line_from=1 + bisect_right(break_ends, pos),
                line_to=1 + bisect_right(break_ends, end - 1),
            )
        )
        pos = end
    return segments


def header(title: str, short: str, index: int, total: int) -> str:
    return f"# {title} {short} 第{index}段(共{total}段)\n\n"
