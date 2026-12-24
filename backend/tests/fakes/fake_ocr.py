"""可控的假 OCR:換掉 `ocr.service` 的 `availability` 與 `recognize`,不起子行程。

頁面靠尺寸認(`page_spec` 的寬依 pdf_page 遞增、高固定),方向靠左上角的黑色記號認。
"""

import asyncio
import io
from collections import defaultdict

from PIL import Image, ImageDraw
from pytest import MonkeyPatch

from app.services.ocr import service as ocr
from app.services.ocr.protocol import OcrBox, OcrFailedError, OcrPage
from tests.unit.scan_fixture import ImagePage, build_pdf

HEIGHT_PT = 300
_DPI = 200


def _width_pt(pdf_page: int) -> int:
    return 200 + 10 * pdf_page


def page_spec(pdf_page: int, label: str = "") -> ImagePage:
    """第 `pdf_page` 頁(1~9)的掃描頁;`label` 讓同一頁碼的畫面不同。"""
    width, height = _width_pt(pdf_page), HEIGHT_PT
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 30, 30), fill=0)
    draw.text((60, 100), f"p{pdf_page} {label}", fill=0)
    return ImagePage(image, (float(width), float(height)))


def fake_pdf(pages: int) -> bytes:
    return build_pdf([page_spec(n) for n in range(1, pages + 1)])


def _identify(png: bytes) -> tuple[int, int, int, int]:
    """(pdf_page, 順時針角度, 寬, 高)。"""
    image = Image.open(io.BytesIO(png)).convert("L")
    width, height = image.size
    corners = {0: (20, 20), 90: (width - 20, 20), 180: (width - 20, height - 20), 270: (20, height - 20)}
    angle = min(corners, key=lambda a: image.getpixel(corners[a]))  # type: ignore[arg-type, return-value]
    short_px = height if angle in (90, 270) else width
    pdf_page = round((short_px * 72 / _DPI - 200) / 10)
    return pdf_page, angle, width, height


def box(text: str, x: float, y: float, width: float = 200, height: float = 24, score: float = 0.99) -> OcrBox:
    return OcrBox(((x, y), (x + width, y), (x + width, y + height), (x, y + height)), text, score)


def default_boxes(pdf_page: int, width: int, height: int) -> list[OcrBox]:
    return [box(f"第{pdf_page}頁辨識文字", 40, height * 0.3)]


class FakeOcr:
    def __init__(self, monkeypatch: MonkeyPatch) -> None:
        self.state = ocr.Availability(True)
        self.calls: list[tuple[int, int]] = []  # (pdf_page, 角度)
        self.boxes: dict[tuple[int, int], list[OcrBox]] = {}
        self.errors: dict[int, list[str]] = defaultdict(list)  # 每次呼叫取走一個錯誤碼
        self.always: dict[int, str] = {}  # 每次都失敗
        self.gates: dict[int, asyncio.Event] = {}  # 停住該頁直到 set
        self.started: dict[int, asyncio.Event] = defaultdict(asyncio.Event)
        self.running = 0
        self.max_running = 0
        monkeypatch.setattr(ocr, "availability", lambda: self.state)
        monkeypatch.setattr(ocr, "recognize", self.recognize)

    def uninstall(self, code: str = "not_installed", action: str | None = "install") -> None:
        self.state = ocr.Availability(False, code, action=action)

    def install(self) -> None:
        self.state = ocr.Availability(True)

    def stall(self, pdf_page: int) -> asyncio.Event:
        self.gates[pdf_page] = asyncio.Event()
        return self.gates[pdf_page]

    def pages(self) -> list[int]:
        return [pdf_page for pdf_page, _angle in self.calls]

    async def recognize(self, png: bytes) -> OcrPage:
        pdf_page, angle, width, height = _identify(png)
        self.calls.append((pdf_page, angle))
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            self.started[pdf_page].set()
            if pdf_page in self.gates:
                await self.gates[pdf_page].wait()
            await asyncio.sleep(0)
            if not self.state.available:
                assert self.state.code is not None
                raise ocr.OcrUnavailableError(self.state.code)
            if pdf_page in self.always:
                raise OcrFailedError(self.always[pdf_page])
            if self.errors[pdf_page]:
                raise OcrFailedError(self.errors[pdf_page].pop(0))
            found = self.boxes.get((pdf_page, angle))
            if found is None:
                found = default_boxes(pdf_page, width, height)
            return OcrPage(width, height, tuple(found), "fake/1")
        finally:
            self.running -= 1
