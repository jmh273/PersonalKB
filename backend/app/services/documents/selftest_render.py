"""打包版自測的算繪檢查用 PDF(pdf-ocr D15)。

只有一個向量填滿的黑色正方形,**沒有任何字型**:算繪結果不取決於這台電腦裝了哪些字型。
頁面 144 x 144 pt,正方形在左上(PDF 座標 x 18~54、y 90~126);130 DPI 時圖為 260 x 260 像素,
正方形約在 x、y 32~98。中文的 `selftest_pdf.py` 只用來檢查抽字。
"""

_CONTENT = b"0 g 18 90 36 36 re f"

_OBJECTS = (
    b"<< /Type /Catalog /Pages 2 0 R >>",
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 144 144] /Resources << >> /Contents 4 0 R >>",
    b"<< /Length %d >>\nstream\n%s\nendstream" % (len(_CONTENT), _CONTENT),
)


def _assemble(objects: tuple[bytes, ...]) -> bytes:
    body = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    xref = len(body)
    body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        body += b"%010d 00000 n \n" % offset
    body += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(body)


RENDER_CHECK_PDF: bytes = _assemble(_OBJECTS)
