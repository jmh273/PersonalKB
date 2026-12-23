"""PDF 文字抽取(design D1、D2、D4~D6):位元組 → `ExtractedDoc`,純函式。

用 `pdfminer.six` 的 `extract_pages` 逐頁做版面分析,每個 `LTTextLine` 一行、記得所屬頁碼(1 起,
頁面樹順序);行號全文件連續編;只有空白的行不收。換掉舊函式庫的原因:美編刊物的字型沒有可用的
ToUnicode,舊函式庫把 CID 當碼位輸出,整頁抽成亂碼卻不報錯;pdfminer 依 `CIDSystemInfo` 查 CID→Unicode 對照表。

每行先把 `(cid:N)` 換成 U+FFFD、再還原相容表意字,之後才依 `pdf_text.classify_page` 判頁:
`empty`(非空白字數低於門檻)與 `garbled`(非預期字元過多)的頁整頁丟掉,警告列出頁碼。

🔴 抽取結果就是 `PDF_SEGMENTER` 的內容:改 `LAPARAMS`、`PDFMINER_VERSION`(升級套件)、`pdf_text` 的門檻或
白名單,MUST 同時升 `doc_segmenter.PDF_SEGMENTER`。
"""

import io
import logging
from collections.abc import Iterator
from typing import Any

from pdfminer.high_level import extract_pages
from pdfminer.layout import (
    LAParams,
    LTFigure,
    LTImage,
    LTPage,
    LTTextContainer,
    LTTextLine,
)
from pdfminer.pdfdocument import PDFDocument, PDFEncryptionError
from pdfminer.pdfparser import PDFParser

from app.services.documents.model import ExtractedDoc, ExtractError, Line, PdfPage
from app.services.documents.page_numbers import is_footer, parse_page_number
from app.services.documents.pdf_text import (
    MIN_PAGE_CHARS as MIN_PAGE_CHARS,  # 重新匯出(舊測試與呼叫端)
)
from app.services.documents.pdf_text import (
    classify_page,
    fold_compat_ideographs,
    replace_cid_placeholders,
)

# pdfminer 會以 logging 大量輸出警告(缺 CropBox、字型寬度…),避免伺服器主控台被灌滿。
logging.getLogger("pdfminer").setLevel(logging.ERROR)

MAX_LISTED_PAGES = 10

REASON_NO_TEXT = "這份 PDF 沒有文字(可能是掃描檔),目前不支援"
REASON_ENCRYPTED = "這份 PDF 有密碼保護,目前不支援"
REASON_GARBLED = "這份 PDF 抽出的文字無法辨識(可能是字型編碼問題),目前不支援"

# 釘死的套件版本(與 pyproject.toml 一致;測試比對 importlib.metadata)。升級 MUST 同時升 PDF_SEGMENTER。
PDFMINER_VERSION = "20260107"

# 預設值只開 all_texts:讓 Form XObject(LTFigure)裡的字也做版面分析、分成行(design D2)。
# detect_vertical 維持 False(直排標題會一字一行,不影響頁碼與搜尋)。
LAPARAMS = LAParams(all_texts=True)


def page_list(pages: list[int]) -> str:
    listed = "、".join(str(p) for p in pages[:MAX_LISTED_PAGES])
    suffix = f"等共 {len(pages)} 頁" if len(pages) > MAX_LISTED_PAGES else "頁"
    return f"第 {listed} {suffix}"


def _text_lines(node: Any) -> Iterator[LTTextLine]:
    """依出現順序遞迴收集 `LTTextLine`(進入 LTTextBox、LTFigure),一個 LTTextLine 的文字就是一行。"""
    if isinstance(node, LTTextLine):
        yield node
    elif isinstance(node, LTTextContainer | LTFigure | LTPage):
        for child in node:
            yield from _text_lines(child)


def _check_has_page_tree(data: bytes) -> None:
    """pdfminer 對嚴重損毀的檔有時不丟例外、只是沒有頁;沒有 /Pages 一律視為無法讀取。"""
    document = PDFDocument(PDFParser(io.BytesIO(data)), password="")
    if "Pages" not in document.catalog:
        raise ExtractError("無法讀取這份 PDF:找不到頁面")


def _has_image(node: Any) -> bool:
    if isinstance(node, LTImage):
        return True
    return isinstance(node, LTFigure | LTPage) and any(_has_image(child) for child in node)


def _read_page(layout: LTPage) -> PdfPage:
    lines: list[str] = []
    footers: list[tuple[float, int]] = []  # (離頁頂的距離, 印刷頁碼)
    for element in _text_lines(layout):
        # 先換 (cid:N)、再還原相容表意字;只有空白的行不收
        raw = element.get_text().removesuffix("\n")
        text = fold_compat_ideographs(replace_cid_placeholders(raw))
        if not text.strip():
            continue
        lines.append(text)
        from_top = layout.y1 - (element.y0 + element.y1) / 2  # pdfminer 的 y 向上
        number = parse_page_number(text)
        if number is not None and is_footer(from_top, layout.height):
            footers.append((from_top, number))
    printed_page = max(footers)[1] if footers else None
    return PdfPage(lines, classify_page("\n".join(lines)), _has_image(layout), printed_page)


def read_pdf_pages(data: bytes) -> list[PdfPage]:
    """逐頁讀文字層並分類;讀不了(加密、損毀)→ ExtractError。沒有任何文字不算錯,由呼叫端決定。"""
    try:
        _check_has_page_tree(data)
        return [
            _read_page(layout)
            for layout in extract_pages(io.BytesIO(data), password="", laparams=LAPARAMS)
        ]
    except ExtractError:
        raise
    except PDFEncryptionError as exc:  # 含 PDFPasswordIncorrect:空密碼打不開
        raise ExtractError(REASON_ENCRYPTED) from exc
    except Exception as exc:  # noqa: BLE001 - 解析不受信任的檔案:任何失敗都是「無法讀取」
        raise ExtractError(f"無法讀取這份 PDF:{str(exc) or type(exc).__name__}") from exc


def _warnings(empty_pages: list[int], garbled_pages: list[int]) -> list[str]:
    warnings: list[str] = []
    if empty_pages:
        warnings.append(f"{page_list(empty_pages)}沒有文字,這幾頁不會被搜尋到")
    if garbled_pages:
        warnings.append(
            f"{page_list(garbled_pages)}抽出的文字無法辨識(可能是字型編碼問題),這幾頁不會被搜尋到"
        )
    return warnings


def extract_pdf(data: bytes) -> ExtractedDoc:
    """只用文字層的抽取(打包版自測);沒有任何可用的頁就拒絕。"""
    pages = read_pdf_pages(data)
    lines: list[Line] = []
    empty_pages: list[int] = []
    garbled_pages: list[int] = []
    for number, page in enumerate(pages, start=1):
        if page.kind == "empty":
            # 低於門檻的頁整頁丟掉(掃描檔常疊頁碼等零星文字)。
            empty_pages.append(number)
        elif page.kind == "garbled":
            garbled_pages.append(number)  # 亂碼進索引就是要防的事:整頁丟掉
        else:
            for text in page.lines:
                lines.append(Line(no=len(lines) + 1, text=text, page=number))
    if len(empty_pages) + len(garbled_pages) == len(pages):  # 沒有任何 ok 頁(含 0 頁)
        raise ExtractError(REASON_GARBLED if garbled_pages else REASON_NO_TEXT)
    warnings = _warnings(empty_pages, garbled_pages)
    return ExtractedDoc("pdf", lines, warnings)
