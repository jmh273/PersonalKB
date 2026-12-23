"""從一句逐字稿找出講到的頁碼(page-links D1):純函式,不用 LLM、不連網。

只認緊鄰「頁」(中間可有空白)的數字:阿拉伯數字、「第」+數字、兩個字以上的中文數字。
改動規則時 MUST 改 `EXTRACT_RULE`:既有的錄音靠它得知要重新解析。
"""

import re
import unicodedata
from dataclasses import dataclass

EXTRACT_RULE = "pages/1"

_CHINESE = "零〇一二兩三四五六七八九十百"
_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

_MENTION = re.compile(
    r"(?:"
    # 阿拉伯數字:前面不是數字,也不是「數字加小數點」。MUST NOT 擋「數字加逗號」:正規化後的全形逗號就是 `,`
    r"(?<![0-9])(?<![0-9]\.)(?P<arabic>[0-9]{1,4})"
    rf"|(?P<ordinal>第\s*)?(?<![{_CHINESE}千])(?P<chinese>[{_CHINESE}]+)"
    r")\s*頁"
)

_ONE = "[一二三四五六七八九]"
_TENS = f"(?:{_ONE}?十{_ONE}?)"
# 1 到 999 的標準寫法:「一百一十五」可以,「一百五」「一百十五」不算
_GRAMMAR = re.compile(
    rf"(?:(?P<h>[一二兩三四五六七八九])百(?:[零〇](?P<u>{_ONE})|(?P<t>{_ONE}十{_ONE}?))?|(?P<low>{_TENS}|{_ONE}))"
)
_CORRECTIONS = ("對不起", "不是", "講錯")


@dataclass(frozen=True)
class Extraction:
    pages: list[int]
    corrected: bool


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _below_hundred(text: str) -> int:
    if "十" not in text:
        return _DIGITS[text]
    tens, _, ones = text.partition("十")
    return (_DIGITS[tens] if tens else 1) * 10 + (_DIGITS[ones] if ones else 0)


def _chinese_number(text: str) -> int | None:
    found = _GRAMMAR.fullmatch(text)
    if found is None or text.startswith("一十"):
        return None
    if found["low"] is not None:
        return _below_hundred(found["low"])
    hundreds = (2 if found["h"] == "兩" else _DIGITS[found["h"]]) * 100
    if found["u"] is not None:
        return hundreds + _DIGITS[found["u"]]
    return hundreds + (_below_hundred(found["t"]) if found["t"] is not None else 0)


def _value(match: re.Match[str]) -> int | None:
    if match["arabic"] is not None:
        return int(match["arabic"]) or None
    if match["ordinal"] is None and len(match["chinese"]) < 2:
        return None  # 單一中文數字前面沒有「第」:「一頁」「那三頁」不是頁碼
    return _chinese_number(match["chinese"])


def find_mentions(text: str) -> list[tuple[int, int, int]]:
    """已正規化的文字裡每一次講到頁碼:(起, 迄, 頁碼),依出現順序、不去重。"""
    found = ((m.start(), m.end(), _value(m)) for m in _MENTION.finditer(text))
    return [(start, end, page) for start, end, page in found if page is not None]


def extract_pages(text: str) -> Extraction:
    """同句同頁只留第一次;同句有不同頁而第一個頁碼之後出現更正用語 → 只取最後一個並標記。"""
    normalized = normalize(text)
    mentions = find_mentions(normalized)
    pages = list(dict.fromkeys(page for _start, _end, page in mentions))
    if len(pages) > 1:
        after = normalized[mentions[0][1] :].replace("是不是", "")
        if any(word in after for word in _CORRECTIONS):
            return Extraction(pages[-1:], True)
    return Extraction(pages, False)
