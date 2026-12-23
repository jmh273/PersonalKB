"""頁面算繪(pdf-ocr D6、D8):尺寸、角度、上限、壞檔、加密、頁面識別與 PDFium 序列化。"""

import ast
import asyncio
import io
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from app.services.documents import pdf_render
from tests.unit.pdf_fixture import aes_encrypted_pdf, encrypted_pdf
from tests.unit.scan_fixture import ImagePage, blank_image, build_pdf, dots_image

APP_DIR = Path(pdf_render.__file__).resolve().parents[2]


def _corner_pdf() -> bytes:
    """直向 A4,只有左上角一塊黑。"""
    image = blank_image(595, 842)
    ImageDraw.Draw(image).rectangle((0, 0, 99, 49), fill=0)
    return build_pdf([ImagePage(image)])


async def test_view_and_ocr_sizes_follow_the_dpi() -> None:
    data = build_pdf([None])
    view = await pdf_render.render_page(data, 1, pdf_render.VIEW_DPI)
    ocr = await pdf_render.render_page(data, 1, pdf_render.OCR_DPI)
    assert view.size == (1075, 1521)  # ceil(595 x 130/72), ceil(842 x 130/72)
    assert ocr.size == (1653, 2339)  # ceil(595 x 200/72), ceil(842 x 200/72)


@pytest.mark.parametrize(
    ("rotation", "size", "black"),
    [
        (0, (595, 842), (20, 20)),  # 左上
        (90, (842, 595), (821, 20)),  # 右上
        (180, (595, 842), (574, 821)),  # 右下
        (270, (842, 595), (20, 574)),  # 左下
    ],
)
async def test_extra_rotation_is_clockwise(rotation: int, size: tuple[int, int], black: tuple[int, int]) -> None:
    image = (await pdf_render.render_page(_corner_pdf(), 1, 72, rotation)).convert("L")
    assert image.size == size
    assert image.getpixel(black) == 0
    opposite = (size[0] - 1 - black[0], size[1] - 1 - black[1])
    assert image.getpixel(opposite) == 255


async def test_huge_page_is_scaled_down_to_the_long_edge_limit() -> None:
    data = build_pdf([ImagePage(blank_image(), size_pt=(14400.0, 7200.0))])
    image = await pdf_render.render_page(data, 1, pdf_render.OCR_DPI)
    assert image.size == (4000, 2000)


async def test_jpeg_and_png_can_be_opened_again() -> None:
    image = await pdf_render.render_page(_corner_pdf(), 1, 72)
    for encoded, fmt in ((pdf_render.encode_jpeg(image), "JPEG"), (pdf_render.encode_png(image), "PNG")):
        reopened = Image.open(io.BytesIO(encoded))
        assert (reopened.format, reopened.size) == (fmt, (595, 842))


@pytest.mark.parametrize(("data", "pdf_page"), [(b"%PDF-1.4\n garbage", 1), (build_pdf([None]), 0), (build_pdf([None]), 2)])
async def test_broken_file_and_out_of_range_page_raise_render_error(data: bytes, pdf_page: int) -> None:
    with pytest.raises(pdf_render.RenderError, match="這一頁無法轉成圖片"):
        await pdf_render.render_page(data, pdf_page, 72)


async def test_page_count() -> None:
    assert await pdf_render.page_count(build_pdf([None, None, None])) == 3
    with pytest.raises(pdf_render.RenderError):
        await pdf_render.page_count(b"not a pdf")


async def test_empty_password_opens_but_a_user_password_fails() -> None:
    assert await pdf_render.page_count(aes_encrypted_pdf("", "AES-256")) == 1
    await pdf_render.render_page(aes_encrypted_pdf("", "AES-256"), 1, 72)
    with pytest.raises(pdf_render.RenderError):
        await pdf_render.render_page(encrypted_pdf(), 1, 72)


async def test_identity_is_stable_and_one_character_changes_it() -> None:
    first = build_pdf([ImagePage(dots_image(["total 100 box"]))])
    again = build_pdf([ImagePage(dots_image(["total 100 box"]))])
    changed = build_pdf([ImagePage(dots_image(["total 101 box"]))])
    identity = await pdf_render.page_identity(first, 1)
    assert identity is not None and len(identity) == 64
    assert await pdf_render.page_identity(again, 1) == identity
    assert await pdf_render.page_identity(changed, 1) != identity


async def test_identity_is_none_when_the_page_cannot_be_rendered() -> None:
    assert await pdf_render.page_identity(build_pdf([None]), 9) is None


async def test_twenty_concurrent_requests_open_one_document_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    original = pdf_render._open_document
    guard = threading.Lock()
    active = peak = 0

    @contextmanager
    def counting(data: bytes) -> Iterator[Any]:
        nonlocal active, peak
        with original(data) as document:
            with guard:
                active += 1
                peak = max(peak, active)
            try:
                time.sleep(0.01)
                yield document
            finally:
                with guard:
                    active -= 1

    monkeypatch.setattr(pdf_render, "_open_document", counting)
    data = _corner_pdf()
    images = await asyncio.gather(*(pdf_render.render_page(data, 1, 36) for _ in range(20)))
    assert len(images) == 20
    assert peak == 1


def test_only_pdf_render_imports_pypdfium2() -> None:
    importers: list[str] = []
    for path in APP_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(name.split(".")[0].startswith("pypdfium2") for name in names):
                importers.append(path.relative_to(APP_DIR).as_posix())
    assert sorted(set(importers)) == ["services/documents/pdf_render.py"]
