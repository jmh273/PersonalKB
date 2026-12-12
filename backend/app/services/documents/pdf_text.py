"""PDF 抽出文字的後處理(design D3、D4):純函式,不 import pdfminer。

- `replace_cid_placeholders`:pdfminer 對不到 Unicode 的字碼會輸出字面的 `(cid:N)`,換成一個 U+FFFD;
- `fold_compat_ideographs`:只把 CJK 相容表意字與康熙部首逐字換成一般漢字(不對全文做 NFKC);
- `classify_page`:頁分成 empty / garbled / ok。

🔴 門檻與白名單是起點,未量測;以真實 PDF 校準。改門檻或白名單 MUST 升 `PDF_SEGMENTER`。
"""

import re
import unicodedata
from fractions import Fraction
from typing import Literal

# 每頁「非空白字元數」的門檻:低於它的頁整頁不收(掃描檔常疊頁碼等零星文字)。
MIN_PAGE_CHARS = 10  # 起點,未量測;以真實 PDF 調整

# 亂碼判定:非預期字元個數 >= 最少個數,且 >= 比例 × 非空白字數。
GARBLED_MIN_CHARS = 10  # 起點,未量測;以真實 PDF 校準
GARBLED_RATIO = Fraction(3, 10)  # 起點,未量測;以真實 PDF 校準(用有理數,邊界不受浮點影響)

PageKind = Literal["empty", "garbled", "ok"]

_CID_PATTERN = re.compile(r"\(cid:\d+\)")

# 預期字元白名單(閉區間,design D4 的表逐列照抄)。不在表內的都算非預期。
EXPECTED_RANGES: tuple[tuple[int, int], ...] = (
    (0x0020, 0x007E),  # 可列印 ASCII
    (0x00A0, 0x036F),  # Latin-1、拉丁擴充 A/B、IPA、修飾符號、組合附加符號
    (0x0370, 0x03FF),  # 希臘字母
    (0x1100, 0x11FF),  # 韓文字母
    (0xAC00, 0xD7AF),  # 韓文音節
    (0x1E00, 0x1EFF),  # 拉丁擴充附加
    (0x2000, 0x2BFF),  # 一般標點、上下標、貨幣、箭頭、數學運算子、技術符號、框線、幾何、雜項符號等
    (0x2E80, 0x2FDF),  # 部首補充、康熙部首
    (0x2FF0, 0x2FFF),  # 漢字結構描述字元
    (0x3000, 0x4DBF),  # CJK 標點、假名、注音、CJK 相容、擴充 A
    (0x4E00, 0x9FFF),  # CJK 統一表意字
    (0xF900, 0xFAFF),  # CJK 相容表意字(已還原,保險起見列入)
    (0xFB00, 0xFB06),  # 拉丁連字
    (0xFE10, 0xFE1F),  # 直排標點
    (0xFE30, 0xFE6F),  # CJK 相容形式、小型標點
    (0xFF01, 0xFFEF),  # 全形與半形形式
    (0x1D400, 0x1D7FF),  # 數學英數符號
    (0x1F100, 0x1F1FF),  # 圈號英數補充
    (0x1F300, 0x1FAFF),  # 表情與圖形符號
    (0x20000, 0x3FFFF),  # CJK 擴充 B 以後、相容表意字補充
)

# 相容表意字還原的三個區段(閉區間)。
_FOLD_RANGES: tuple[tuple[int, int], ...] = (
    (0xF900, 0xFAFF),  # CJK 相容表意字
    (0x2F800, 0x2FA1F),  # CJK 相容表意字補充
    (0x2F00, 0x2FDF),  # 康熙部首
)


def replace_cid_placeholders(text: str) -> str:
    """每個 `(cid:N)` 換成一個 U+FFFD(檢視頁看得到「這裡有字沒抽出來」,計數時算一個非預期字元)。"""
    return _CID_PATTERN.sub("�", text)


def _in_ranges(cp: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(lo <= cp <= hi for lo, hi in ranges)


def fold_compat_ideographs(text: str) -> str:
    """只換三個區段的字(逐字 NFKC);其他字原樣保留。三區段的 NFKC 結果都是單一碼位,行長不變。"""
    return "".join(
        unicodedata.normalize("NFKC", ch) if _in_ranges(ord(ch), _FOLD_RANGES) else ch
        for ch in text
    )


def non_space_chars(text: str) -> int:
    return len("".join(text.split()))  # str.split() 以 Unicode 空白(含全形空白)切開


def unexpected_chars(text: str) -> int:
    """非空白字元中,不在 `EXPECTED_RANGES` 內的個數。"""
    return sum(
        1 for ch in "".join(text.split()) if not _in_ranges(ord(ch), EXPECTED_RANGES)
    )


def classify_page(text: str) -> PageKind:
    n = non_space_chars(text)
    if n < MIN_PAGE_CHARS:
        return "empty"
    u = unexpected_chars(text)
    if u >= GARBLED_MIN_CHARS and Fraction(u, n) >= GARBLED_RATIO:
        return "garbled"
    return "ok"
