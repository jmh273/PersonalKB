"""PDF 文字抽取(design D5):位元組 → `ExtractedDoc`,純函式。

預設用 `pypdf`(純 Python、不需資料檔,凍結風險最低);換函式庫只改這個模組。
每行帶所屬頁碼(1 起);行號全文件連續編;只有空白的行不收(PDF 的換行沒有語意,空行只是雜訊);
非空白字數低於門檻的頁整頁不收(警告列出頁碼)。
"""

import io

from pypdf import PdfReader
from pypdf.errors import DependencyError

from app.services.documents.model import ExtractedDoc, ExtractError, Line

# 每頁「非空白字元數」的門檻:每一頁都少於它 → 拒絕(掃描檔)。
MIN_PAGE_CHARS = 10  # 起點,未量測;以真實 PDF 調整
MAX_LISTED_PAGES = 10

REASON_NO_TEXT = "這份 PDF 沒有文字(可能是掃描檔),目前不支援"
REASON_ENCRYPTED = "這份 PDF 有密碼保護,目前不支援"


def _non_space_chars(text: str) -> int:
    return len("".join(text.split()))  # str.split() 以 Unicode 空白(含全形空白)切開


def _page_list(pages: list[int]) -> str:
    listed = "、".join(str(p) for p in pages[:MAX_LISTED_PAGES])
    suffix = f"等共 {len(pages)} 頁" if len(pages) > MAX_LISTED_PAGES else "頁"
    return f"第 {listed} {suffix}"


def _open(data: bytes) -> PdfReader:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except DependencyError as exc:  # AES 需要 cryptography,沒裝 → 當作打不開
            raise ExtractError(REASON_ENCRYPTED) from exc
        if not decrypted:
            raise ExtractError(REASON_ENCRYPTED)
    return reader


def extract_pdf(data: bytes) -> ExtractedDoc:
    try:
        reader = _open(data)
        page_texts = [page.extract_text() or "" for page in reader.pages]
    except ExtractError:
        raise
    except Exception as exc:  # noqa: BLE001 - 解析不受信任的檔案:任何失敗都是「無法讀取」
        raise ExtractError(f"無法讀取這份 PDF:{str(exc) or type(exc).__name__}") from exc

    lines: list[Line] = []
    empty_pages: list[int] = []
    for number, text in enumerate(page_texts, start=1):
        if _non_space_chars(text) < MIN_PAGE_CHARS:
            # 低於門檻的頁整頁丟掉(警告說「不會被搜尋到」就必須成立;掃描檔常疊頁碼等零星文字)。
            empty_pages.append(number)
            continue
        for raw in text.split("\n"):
            if raw.strip():
                lines.append(Line(no=len(lines) + 1, text=raw, page=number))
    if len(empty_pages) == len(page_texts):  # 含 0 頁
        raise ExtractError(REASON_NO_TEXT)
    warnings = (
        [f"{_page_list(empty_pages)}沒有文字,這幾頁不會被搜尋到"] if empty_pages else []
    )
    return ExtractedDoc("pdf", lines, warnings)
