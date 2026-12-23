"""產生自測圖與測試用的淡字圖。文字全部自編,不取材自任何書籍、講義或使用者資料。

產出的 PNG 提交進 repo;字型只在畫圖時讀,不隨附。
  uv run python tools/make_selftest_image.py [--font <字型檔>]
"""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pkb_ocr.selftest import EXPECTED_LINES, SELFTEST_IMAGE  # noqa: E402

DEFAULT_FONT = r"C:\Windows\Fonts\msjh.ttc"
FAINT_IMAGE = ROOT / "tests" / "assets" / "faint.png"
# 淡字行只留上面這麼多列像素:引擎仍偵測得到,但信心值低於預設門檻 0.5。
FAINT_KEPT_ROWS = 56


def _canvas(width: int, height: int) -> Image.Image:
    return Image.new("L", (width, height), 255)


def _write(image: Image.Image, font_path: str, size: int, top: int, text: str) -> None:
    ImageDraw.Draw(image).text((40, top), text, font=ImageFont.truetype(font_path, size), fill=0)


def selftest_image(font_path: str) -> Image.Image:
    image = _canvas(900, 260)
    for row, text in enumerate(EXPECTED_LINES):
        _write(image, font_path, 44, 40 + row * 110, text)
    return image


def faint_image(font_path: str) -> Image.Image:
    image = _canvas(1000, 300)
    _write(image, font_path, 44, 30, "清楚的第一行文字")
    low = _canvas(1000, 120)
    _write(low, font_path, 40, 30, "淡色模糊的字句")
    low.paste(255, (0, FAINT_KEPT_ROWS, 1000, 120))
    image.paste(low, (0, 160))
    return image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--font", default=DEFAULT_FONT)
    font = parser.parse_args().font
    for path, image in ((SELFTEST_IMAGE, selftest_image(font)), (FAINT_IMAGE, faint_image(font))):
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, optimize=True)
        print(f"{path.name}: {path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
