"""產生 `scripts/smoke-scan.pdf`(pdf-ocr D15):打包版冒煙用的 5 頁 PDF,文字全是自編的。

    uv run python -m tools.make_scan_pdf

- 第 1 頁:有文字層(預定義 CMap、字型不內嵌)。
- 第 2 頁:掃描頁,沒有頁碼。
- 第 3~5 頁:掃描頁,頁尾印 1、2、3(PDF 頁碼 − 印刷頁碼 = 2)。
- 第 5 頁:內文橫放(需順時針轉 90 度),頁碼印在未轉正時的頁尾。

掃描頁是點陣圖(150 DPI),PDF 內不嵌任何字型;點陣化用 Noto Sans TC(SIL Open Font License)。
提交的檔由這支產生一次;內容要改才重跑。
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tests.unit.scan_fixture import ImagePage, PageSpec, TextPage, build_pdf

OUTPUT = Path(__file__).resolve().parents[2] / "scripts" / "smoke-scan.pdf"
DEFAULT_FONT = Path("C:/Windows/Fonts/NotoSansTC-VF.ttf")

WIDTH, HEIGHT = 1240, 1754  # A4 於 150 DPI
FOOTER_Y = 1701  # 頁碼中心:頁高的 0.97

TEXT_PAGE = (
    "冒煙測試用的自編講義",
    "這一頁有文字層不需要辨識",
    "書架上放著三本藍色筆記本",
    "週末整理陽台與廚房的收納",
)

SCAN_PAGES: tuple[tuple[str, ...], ...] = (
    (
        "第二頁是掃描圖沒有頁碼",
        "公園裡的榕樹剛修剪完畢",
        "下午三點圖書館舉辦說書活動",
        "記得攜帶水壺和雨傘出門",
        "市場的青菜今天特別新鮮",
        "晚餐準備番茄炒蛋與清湯",
    ),
    (
        "腳踏車保養要先檢查煞車",
        "鏈條上油之後擦掉多餘部分",
        "輪胎氣壓每兩週量一次",
        "夜間騎乘一定要開車燈",
        "雨天過後記得清潔車架",
        "長途出發前準備備用內胎",
    ),
    (
        "陽台盆栽每天早上澆水",
        "薄荷喜歡半日照的位置",
        "迷迭香的土壤要排水良好",
        "春天是換盆最合適的季節",
        "葉片發黃可能是水分太多",
        "收成後的香草可以晒乾保存",
    ),
    (
        "橫放頁面記錄烘焙步驟",
        "麵粉過篩之後加入雞蛋",
        "奶油要在室溫下放軟",
        "烤箱預熱到一百八十度",
        "模具內側先抹一層薄油",
        "出爐後放涼再脫模切片",
        "密封冷藏可以保存三天",
    ),
)


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(path), size)
    font.set_variation_by_name("Regular")  # 可變字型的預設是最細的字重
    return font


def _blank(width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    return Image.new("L", (width, height), 255)


def _draw_lines(image: Image.Image, font: ImageFont.FreeTypeFont, lines: tuple[str, ...]) -> None:
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        draw.text((130, 160 + number * 100), line, font=font, fill=0)


def _footer(image: Image.Image, font: ImageFont.FreeTypeFont, printed_page: int) -> None:
    ImageDraw.Draw(image).text((image.width // 2, FOOTER_Y), str(printed_page), font=font, fill=0, anchor="mm")


def _scan_images(font_path: Path) -> list[Image.Image]:
    body, footer = _font(font_path, 48), _font(font_path, 32)
    images: list[Image.Image] = []
    for index, lines in enumerate(SCAN_PAGES):
        printed_page = index  # 第 2 頁(index 0)沒有頁碼;第 3~5 頁是 1~3
        page = _blank()
        if index < 3:
            _draw_lines(page, body, lines)
        else:
            sideways = _blank(1500, 1000)
            _draw_lines(sideways, body, lines)
            page.paste(sideways.rotate(90, expand=True), (120, 100))
        if printed_page:
            _footer(page, footer, printed_page)
        images.append(page)
    return images


def make_pdf(font_path: Path) -> bytes:
    pages: list[PageSpec] = [TextPage(TEXT_PAGE)]
    pages += [ImagePage(image) for image in _scan_images(font_path)]
    return build_pdf(pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    args.output.write_bytes(make_pdf(args.font))
    print(f"{args.output}: {args.output.stat().st_size} bytes")


if __name__ == "__main__":
    main()
