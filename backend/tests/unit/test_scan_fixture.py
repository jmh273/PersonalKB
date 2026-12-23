"""提交的 `scripts/smoke-scan.pdf`(pdf-ocr D15):5 頁、只有第 1 頁有文字層、頁尾頁碼的位置與橫放頁。"""

import io
from pathlib import Path

import pypdfium2 as pdfium
from pdfminer.high_level import extract_text
from PIL import Image
from pypdf import PdfReader

SMOKE_PDF = Path(__file__).resolve().parents[3] / "scripts" / "smoke-scan.pdf"


def _render(number: int) -> Image.Image:
    document = pdfium.PdfDocument(SMOKE_PDF.read_bytes())
    try:
        image: Image.Image = document[number - 1].render(scale=1.5).to_pil()
        return image.convert("L")
    finally:
        document.close()


def _ink_runs(image: Image.Image, *, rows: bool) -> list[tuple[int, int]]:
    """有墨的連續列(rows)或行,回傳 [起, 迄)。"""
    ink = image.point(lambda v: 255 if v < 128 else 0)
    size = image.height if rows else image.width
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i in range(size):
        box = (0, i, image.width, i + 1) if rows else (i, 0, i + 1, image.height)
        inked = ink.crop(box).getbbox() is not None
        if inked and start is None:
            start = i
        if not inked and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, size))
    return runs


def test_has_five_portrait_pages_without_embedded_fonts() -> None:
    reader = PdfReader(io.BytesIO(SMOKE_PDF.read_bytes()))
    assert len(reader.pages) == 5
    assert [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages] == [
        (595.0, 842.0)
    ] * 5
    assert b"/FontFile" not in SMOKE_PDF.read_bytes()


def test_only_the_first_page_has_a_text_layer() -> None:
    data = SMOKE_PDF.read_bytes()
    texts = [extract_text(io.BytesIO(data), page_numbers=[i]).strip() for i in range(5)]
    assert len("".join(texts[0].split())) >= 10
    assert texts[1:] == ["", "", "", ""]


def test_footer_numbers_sit_below_95_percent_of_the_unrotated_page() -> None:
    for number in (3, 4, 5):
        image = _render(number)
        top, bottom = _ink_runs(image, rows=True)[-1]
        assert (top + bottom) / 2 >= 0.95 * image.height, number
        footer = image.crop((0, top, image.width, bottom))
        columns = _ink_runs(footer, rows=False)
        assert columns[-1][1] - columns[0][0] < 0.05 * image.width, number  # 單一個數字


def test_second_page_has_no_footer_number() -> None:
    image = _render(2)
    assert _ink_runs(image, rows=True)[-1][1] < 0.9 * image.height


def _text_bands(image: Image.Image, *, rows: bool) -> int:
    """內文(頁尾以上)的文字行帶數:相距不到 10 像素的墨(字與字之間)併成同一帶。"""
    body = image.crop((0, 0, image.width, int(image.height * 0.9)))
    merged: list[tuple[int, int]] = []
    for start, end in _ink_runs(body, rows=rows):
        if merged and start - merged[-1][1] < 10:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return len(merged)


def test_fifth_page_body_runs_sideways() -> None:
    """橫放:內文的行帶是直的(至少 6 條);直向頁的行帶是橫的。"""
    sideways, upright = _render(5), _render(3)
    assert _text_bands(sideways, rows=False) >= 6 and _text_bands(sideways, rows=True) <= 2
    assert _text_bands(upright, rows=True) >= 6 and _text_bands(upright, rows=False) <= 2
