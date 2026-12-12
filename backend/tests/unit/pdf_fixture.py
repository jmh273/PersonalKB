"""手工組出的合成 PDF 夾具(design D12):直接寫 PDF 物件與 xref 的位元組。

為什麼不用 reportlab:授權未查證、要加開發依賴;手工組的 PDF 完全確定,知道裡面的字是什麼,
預期值獨立於被測的抽取器。代價是比真實 PDF 乾淨,所以另有真實檔試抽(tasks 1.8)。

夾具:
- `ascii_pdf(pages)`:Helvetica、每頁一行 `Tj`;空字串的頁不寫內容串流。
- `cjk_identity_pdf(text)`:Type0、`Identity-H`、`ToUnicode` CMap,字型不內嵌(只依賴 ToUnicode)。
- `cjk_predefined_pdf(text)`:Type0、預定義 CMap `UniCNS-UCS2-H`、沒有 `ToUnicode`(舊式 PDF 的形態)。
- `blank_pdf(n)`:沒有內容串流的空白頁。
- `encrypted_pdf()`:以 `pypdf.PdfWriter` 加使用者密碼 `pw`。
- `cns1_identity_pdf(text)`:Type0、`Identity-H`、`CIDSystemInfo` 為 Adobe-CNS1、沒有 ToUnicode(design D8)。
- `identity_no_tounicode_pdf(count)`:Identity-H、`CIDSystemInfo` 為 Adobe-Identity、沒有 ToUnicode(pdfminer 輸出 `(cid:N)`)。
- `form_xobject_pdf(text)`:Helvetica,文字放在 Form XObject 裡,頁面內容只有 `/Fm1 Do`(design D2 的 `all_texts` 證據)。
- `aes_encrypted_pdf(user_password, algorithm)`:以 `pypdf.PdfWriter.encrypt` 對 ascii_pdf 加密,owner 密碼 `owner`。
"""

import io

from pypdf import PdfReader, PdfWriter

ENCRYPT_PASSWORD = "pw"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _assemble(objects: list[bytes]) -> bytes:
    """objects[i] 是第 i+1 號物件的本體(`<<…>>` 或 `<<…>>\\nstream…`);物件 1 MUST 是 Catalog。"""
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode("ascii")
    return bytes(out)


def _stream(content: bytes) -> bytes:
    return b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream"


def _build(pages: list[bytes | None], extra: list[bytes], font_ref: int) -> bytes:
    """物件編號:1 Catalog、2 Pages、3.. 為 extra(字型等,編號由呼叫端依 extra 順序算好 = font_ref 起算)、
    之後每頁兩個物件(Page、內容串流;沒有內容的頁只有 Page)。"""
    first_extra = 3
    page_obj_start = first_extra + len(extra)
    objects: list[bytes] = [b"", b""]
    objects += extra
    kids: list[int] = []
    next_number = page_obj_start
    page_bodies: list[bytes] = []
    content_bodies: list[bytes] = []
    for content in pages:
        page_number = next_number
        kids.append(page_number)
        entry = f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_ref} 0 R >> >>"
        if content is None:
            page_bodies.append((entry + " >>").encode("ascii"))
            next_number += 1
        else:
            page_bodies.append((entry + f" /Contents {page_number + 1} 0 R >>").encode("ascii"))
            content_bodies.append(_stream(content))
            next_number += 2
    # 依編號順序放入:Page、(內容串流)、Page、…
    content_iter = iter(content_bodies)
    for content, page_body in zip(pages, page_bodies, strict=True):
        objects.append(page_body)
        if content is not None:
            objects.append(next(content_iter))
    kids_text = " ".join(f"{k} 0 R" for k in kids)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{kids_text}] /Count {len(kids)} >>".encode("ascii")
    return _assemble(objects)


def ascii_pdf(pages: list[str]) -> bytes:
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    contents: list[bytes | None] = [
        f"BT /F1 12 Tf 72 700 Td ({_escape(text)}) Tj ET".encode("ascii") if text else None for text in pages
    ]
    return _build(contents, [font], font_ref=3)


def blank_pdf(n: int) -> bytes:
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    return _build([None] * n, [font], font_ref=3)


def _tounicode_cmap(chars: list[str]) -> bytes:
    """CID i(1 起)→ chars[i-1] 的 UTF-16BE 十六進位。"""
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
        f"{len(chars)} beginbfchar",
    ]
    for cid, char in enumerate(chars, start=1):
        lines.append(f"<{cid:04X}> <{char.encode('utf-16-be').hex().upper()}>")
    lines += ["endbfchar", "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(lines).encode("ascii")


def cjk_identity_pages_pdf(pages: list[str]) -> bytes:
    """Type0 + Identity-H + ToUnicode;每個不同的字配一個 CID(1 起),字型不內嵌。每個字串一頁。"""
    chars: list[str] = []
    for text in pages:
        for char in text:
            if char not in chars:
                chars.append(char)
    # 物件 3 = Type0 字型、4 = 後代字型、5 = ToUnicode、6 = 字型描述
    type0 = b"<< /Type /Font /Subtype /Type0 /BaseFont /FixtureSans /Encoding /Identity-H /DescendantFonts [4 0 R] /ToUnicode 5 0 R >>"
    descendant = (
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /FixtureSans "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        b"/FontDescriptor 6 0 R /DW 1000 >>"
    )
    descriptor = (
        b"<< /Type /FontDescriptor /FontName /FixtureSans /Flags 4 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>"
    )
    contents: list[bytes | None] = []
    for text in pages:
        hex_codes = "".join(f"{chars.index(char) + 1:04X}" for char in text)
        contents.append(f"BT /F1 12 Tf 72 700 Td <{hex_codes}> Tj ET".encode("ascii"))
    return _build(contents, [type0, descendant, _stream(_tounicode_cmap(chars)), descriptor], font_ref=3)


def cjk_identity_pdf(text: str) -> bytes:
    """單頁的 `cjk_identity_pages_pdf`。"""
    return cjk_identity_pages_pdf([text])


def cjk_predefined_pdf(text: str) -> bytes:
    """Type0 + 預定義 CMap `UniCNS-UCS2-H`、沒有 ToUnicode;字碼是 UCS-2 大端。單頁。"""
    hex_codes = "".join(f"{ord(char):04X}" for char in text)
    type0 = b"<< /Type /Font /Subtype /Type0 /BaseFont /FixtureMing /Encoding /UniCNS-UCS2-H /DescendantFonts [4 0 R] >>"
    descendant = (
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /FixtureMing "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 0 >> "
        b"/FontDescriptor 5 0 R /DW 1000 >>"
    )
    descriptor = (
        b"<< /Type /FontDescriptor /FontName /FixtureMing /Flags 6 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>"
    )
    content = f"BT /F1 12 Tf 72 700 Td <{hex_codes}> Tj ET".encode("ascii")
    return _build([content], [type0, descendant, descriptor], font_ref=3)


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt(user_password=ENCRYPT_PASSWORD)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


# Adobe-CNS1 的 cid:由夾具作者寫死的字面值表,只收測試用到的 13 個字。
# 來源:pdfminer 套件內 `UniCNS-UCS2-H`(Unicode→CID)與 `to-unicode-Adobe-CNS1`(CID→Unicode)資料檔
# (Adobe 公開對照表的複製;撰寫時兩表互相驗證過,每個 CID 反查都回到原字)。
# 🔴 循環風險(design D8):表與被測的 pdfminer 同源,表若錯、兩邊一致錯,測試仍綠;
# 補位是真實檔驗證(tasks 4.6)。
_CNS1_CID = {
    "預": 3947,
    "算": 4177,
    "審": 4402,
    "查": 1887,
    "會": 3638,
    "議": 5700,
    "紀": 1999,
    "錄": 4989,
    "在": 943,
    "週": 3460,
    "三": 615,
    "舉": 5208,
    "行": 1041,
}


def cns1_identity_pdf(text: str) -> bytes:
    """Type0 + Identity-H、CIDSystemInfo 為 Adobe-CNS1、沒有 ToUnicode、字型不內嵌;字碼是 CNS1 的 CID。單頁。

    模擬 design D8 推測的美編刊物字型:抽取器必須靠 CIDSystemInfo 查 CID→Unicode 對照表才抽得出字,
    直接把字碼當 Unicode 的抽取器會得到亂碼。
    """
    hex_codes = "".join(f"{_CNS1_CID[char]:04X}" for char in text)
    type0 = b"<< /Type /Font /Subtype /Type0 /BaseFont /FixtureMing /Encoding /Identity-H /DescendantFonts [4 0 R] >>"
    descendant = (
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /FixtureMing "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 0 >> "
        b"/FontDescriptor 5 0 R /DW 1000 >>"
    )
    descriptor = (
        b"<< /Type /FontDescriptor /FontName /FixtureMing /Flags 6 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>"
    )
    content = f"BT /F1 12 Tf 72 700 Td <{hex_codes}> Tj ET".encode("ascii")
    return _build([content], [type0, descendant, descriptor], font_ref=3)


def identity_no_tounicode_pdf(count: int) -> bytes:
    """Type0 + Identity-H、Adobe-Identity、沒有 ToUnicode;一頁 `count` 個字碼 1..count(抽取器輸出 `(cid:N)`)。"""
    hex_codes = "".join(f"{cid:04X}" for cid in range(1, count + 1))
    type0 = b"<< /Type /Font /Subtype /Type0 /BaseFont /FixtureSans /Encoding /Identity-H /DescendantFonts [4 0 R] >>"
    descendant = (
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /FixtureSans "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        b"/FontDescriptor 5 0 R /DW 1000 >>"
    )
    descriptor = (
        b"<< /Type /FontDescriptor /FontName /FixtureSans /Flags 4 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>"
    )
    content = f"BT /F1 12 Tf 72 700 Td <{hex_codes}> Tj ET".encode("ascii")
    return _build([content], [type0, descendant, descriptor], font_ref=3)


def form_xobject_pdf(text: str) -> bytes:
    """Helvetica 的文字放在 Form XObject 裡,頁面內容只有 `/Fm1 Do`。單頁。"""
    form_content = f"BT /F1 12 Tf 72 700 Td ({_escape(text)}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        (
            b"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Length "
            + str(len(form_content)).encode("ascii")
            + b" >>\nstream\n"
            + form_content
            + b"\nendstream"
        ),
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /XObject << /Fm1 4 0 R >> >> /Contents 6 0 R >>",
        _stream(b"/Fm1 Do"),
    ]
    return _assemble(objects)


def aes_encrypted_pdf(user_password: str, algorithm: str) -> bytes:
    """對 `ascii_pdf(["Budget review on Wednesday"])` 加密;algorithm 為 pypdf 的名稱(`AES-256`、`AES-128`…)。"""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(ascii_pdf(["Budget review on Wednesday"]))))
    writer.encrypt(user_password=user_password, owner_password="owner", algorithm=algorithm)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
