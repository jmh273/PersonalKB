"""PDF 頁面算繪(pdf-ocr D6、D8):整個程式唯一匯入 `pypdfium2` 的模組。

🔴 PDFium 不是執行緒安全的:所有呼叫都送進同一條專用執行緒。不用「鎖加 `to_thread`」,
否則等鎖的執行緒會占滿預設執行緒池,連帶卡住讀檔與元件呼叫。
每次呼叫:開啟位元組 → 處理一頁 → 關閉,不跨呼叫持有文件;不以路徑開啟,免得占住檔案。
點陣圖複製成 Pillow 物件後才離開該執行緒;編碼(`encode_*`)由呼叫端在一般執行緒做。
"""

import asyncio
import hashlib
import io
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import TypeVar

import pypdfium2 as pdfium
from PIL import Image

VIEW_DPI = 130  # 修正畫面的頁面圖
OCR_DPI = 200  # 給辨識元件與頁面識別
MAX_EDGE = 4000  # 長邊像素上限:超大頁面等比縮小,不讓記憶體由 PDF 決定
JPEG_QUALITY = 85
BLANK_DPI = 36  # 只用來看整頁是不是同一個顏色
BLANK_SPREAD = 8  # 最亮與最暗像素差在此以內(256 階)算單一顏色

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdfium")

T = TypeVar("T")


class RenderError(Exception):
    """這一頁(或這個檔)無法轉成圖片。"""

    def __init__(self) -> None:
        super().__init__("這一頁無法轉成圖片")


@contextmanager
def _open_document(data: bytes) -> Iterator[pdfium.PdfDocument]:
    document = pdfium.PdfDocument(data, password="")
    try:
        yield document
    finally:
        document.close()


def _render(data: bytes, pdf_page: int, dpi: int, rotation: int, grayscale: bool) -> Image.Image:
    with _open_document(data) as document:
        if not 1 <= pdf_page <= len(document):
            raise RenderError()
        page = document[pdf_page - 1]
        try:
            # 先由頁面尺寸算比例再算繪;pdfium 的像素數是無條件進位,上限留一點餘裕
            scale = min(dpi / 72, (MAX_EDGE - 0.01) / max(page.get_size()))
            bitmap = page.render(scale=scale, rotation=rotation, grayscale=grayscale)
            try:
                image: Image.Image = bitmap.to_pil().copy()
            finally:
                bitmap.close()
        finally:
            page.close()
    return image


def _count(data: bytes) -> int:
    with _open_document(data) as document:
        return len(document)


def _identity(data: bytes, pdf_page: int) -> str:
    image = _render(data, pdf_page, OCR_DPI, 0, True)
    digest = hashlib.sha256(f"{image.width},{image.height},".encode("ascii"))
    digest.update(image.tobytes())
    return digest.hexdigest()


async def _on_pdfium_thread(function: Callable[[], T]) -> T:
    """任何失敗(含套件丟的各種例外)一律轉成 RenderError:檔案不受信任。"""
    try:
        return await asyncio.get_running_loop().run_in_executor(_executor, function)
    except RenderError:
        raise
    except Exception as exc:  # noqa: BLE001 - 解析不受信任的檔案
        raise RenderError() from exc


async def page_count(data: bytes) -> int:
    return await _on_pdfium_thread(lambda: _count(data))


async def render_page(data: bytes, pdf_page: int, dpi: int, rotation: int = 0) -> Image.Image:
    """`pdf_page` 1 起;`rotation` 是在 PDF 自帶旋轉之上再順時針轉的角度(0/90/180/270)。"""
    return await _on_pdfium_thread(lambda: _render(data, pdf_page, dpi, rotation, False))


async def page_identity(data: bytes, pdf_page: int) -> str | None:
    """頁面畫面的識別:200 DPI 灰階、不套用額外角度的「寬、高、像素」SHA-256;算繪失敗回 None(視為不同頁)。"""
    try:
        return await _on_pdfium_thread(lambda: _identity(data, pdf_page))
    except RenderError:
        return None


async def is_blank(data: bytes, pdf_page: int) -> bool:
    """整頁是單一顏色。算繪失敗回 False:寧可之後標成辨識失敗,不可默默當成沒有內容。"""

    def check() -> bool:
        low, high = _render(data, pdf_page, BLANK_DPI, 0, True).getextrema()
        return bool(int(str(high)) - int(str(low)) <= BLANK_SPREAD)

    try:
        return await _on_pdfium_thread(check)
    except RenderError:
        return False


def encode_jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
