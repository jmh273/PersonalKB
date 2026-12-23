"""小型掃描 PDF 的產生器(pdf-ocr D15):手工組 PDF,點陣頁以 FlateDecode 灰階影像放入,不依賴系統字型。

- `ImagePage`:整頁一張灰階點陣圖(掃描頁);`rotate` 寫成頁面的 `/Rotate`。
- `TextPage`:有文字層的頁,預定義 CMap `UniCNS-UCS2-H`、字型不內嵌。
- `None`:沒有任何內容串流的空白頁。
- `RawPage`:直接給內容串流(向量圖形、壞內容)。

點陣文字用 Pillow 內建字型(`ImageFont.load_default`),只有拉丁字母與數字。
"""

import zlib
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from tests.unit.pdf_fixture import _assemble, _stream

A4 = (595.0, 842.0)


@dataclass(frozen=True)
class ImagePage:
    image: Image.Image
    size_pt: tuple[float, float] = A4
    rotate: int = 0


@dataclass(frozen=True)
class TextPage:
    lines: tuple[str, ...]
    size_pt: tuple[float, float] = A4


@dataclass(frozen=True)
class RawPage:
    content: bytes
    size_pt: tuple[float, float] = A4


PageSpec = ImagePage | TextPage | RawPage | None


def blank_image(width: int = 300, height: int = 424) -> Image.Image:
    return Image.new("L", (width, height), 255)


def dots_image(lines: Sequence[str], width: int = 600, height: int = 848) -> Image.Image:
    """白底黑字的點陣頁,一個字串一行。"""
    image = blank_image(width, height)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=28)
    for number, line in enumerate(lines):
        draw.text((40, 40 + number * 44), line, font=font, fill=0)
    return image


def _text_content(lines: Sequence[str], height: float) -> bytes:
    parts = ["BT /F1 12 Tf"]
    for number, line in enumerate(lines):
        hex_codes = "".join(f"{ord(char):04X}" for char in line)
        parts.append(f"1 0 0 1 72 {height - 72 - number * 24:.0f} Tm <{hex_codes}> Tj")
    parts.append("ET")
    return " ".join(parts).encode("ascii")


def build_pdf(pages: Sequence[PageSpec]) -> bytes:
    # 物件 1 Catalog、2 Pages、3~5 文字層用的字型
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /FixtureMing /Encoding /UniCNS-UCS2-H /DescendantFonts [4 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /FixtureMing "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 0 >> /FontDescriptor 5 0 R /DW 1000 >>",
        b"<< /Type /FontDescriptor /FontName /FixtureMing /Flags 6 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>",
    ]
    kids: list[int] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    for page in pages:
        width, height = A4 if page is None else page.size_pt
        entries = f"/Type /Page /Parent 2 0 R /MediaBox [0 0 {width:g} {height:g}]"
        if isinstance(page, ImagePage):
            gray = page.image.convert("L")
            data = zlib.compress(gray.tobytes(), 9)
            image_ref = add(
                f"<< /Type /XObject /Subtype /Image /Width {gray.width} /Height {gray.height} "
                f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>\n"
                "stream\n".encode("ascii") + data + b"\nendstream"
            )
            content_ref = add(_stream(f"q {width:g} 0 0 {height:g} 0 0 cm /Im0 Do Q".encode("ascii")))
            entries += f" /Resources << /XObject << /Im0 {image_ref} 0 R >> >> /Contents {content_ref} 0 R"
            if page.rotate:
                entries += f" /Rotate {page.rotate}"
        elif isinstance(page, TextPage):
            content_ref = add(_stream(_text_content(page.lines, height)))
            entries += f" /Resources << /Font << /F1 3 0 R >> >> /Contents {content_ref} 0 R"
        elif isinstance(page, RawPage):
            content_ref = add(_stream(page.content))
            entries += f" /Resources << >> /Contents {content_ref} 0 R"
        kids.append(add(f"<< {entries} >>".encode("ascii")))
    kids_text = " ".join(f"{k} 0 R" for k in kids)
    objects[1] = f"<< /Type /Pages /Kids [{kids_text}] /Count {len(kids)} >>".encode("ascii")
    return _assemble(objects)
