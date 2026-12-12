"""打包版自測用的中文 PDF 常數(design D11)。

內容:`tests/unit/pdf_fixture.py` 的 `cjk_predefined_pdf("預算審查會議紀錄在週三舉行")`
(Type0、預定義 CMap `UniCNS-UCS2-H`、`CIDSystemInfo` 為 Adobe-CNS1、沒有 ToUnicode;舊式 PDF 的形態)。
為什麼用預定義 CMap:pdfminer 要抽出這種 PDF 的字,必須載入 `UniCNS-UCS2-H` 與 `to-unicode-Adobe-CNS1`
兩個 CMap 資料檔;打包版少收資料檔就抽不出(`(cid:N)` 或丟例外),自測 ④ 與冒煙的 PDF 讀回才會紅。
以常數存放是因為 `tests/` 不進打包版。產生方式(在 `backend/`):

    uv run python -c "from tests.unit.pdf_fixture import cjk_predefined_pdf; print(cjk_predefined_pdf('預算審查會議紀錄在週三舉行'))"

`tests/unit/test_entrypoint.py` 會以夾具重新產生位元組、與這個常數比對相等,證明來源可重現;
`scripts/smoke_windows.ps1` 內嵌同一份的 base64,由 `tests/unit/test_smoke_pdf_payload.py` 守同源。
"""

SELFTEST_TEXT = "預算審查會議紀錄在週三舉行"

SELFTEST_PDF: bytes = (
    b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /C'
    b'atalog /Pages 2 0 R >>\nendobj\n2 0 '
    b'obj\n<< /Type /Pages /Kids [6 0 R] '
    b'/Count 1 >>\nendobj\n3 0 obj\n<< /Typ'
    b'e /Font /Subtype /Type0 /BaseFont '
    b'/FixtureMing /Encoding /UniCNS-UCS'
    b'2-H /DescendantFonts [4 0 R] >>\nen'
    b'dobj\n4 0 obj\n<< /Type /Font /Subty'
    b'pe /CIDFontType0 /BaseFont /Fixtur'
    b'eMing /CIDSystemInfo << /Registry '
    b'(Adobe) /Ordering (CNS1) /Suppleme'
    b'nt 0 >> /FontDescriptor 5 0 R /DW '
    b'1000 >>\nendobj\n5 0 obj\n<< /Type /F'
    b'ontDescriptor /FontName /FixtureMi'
    b'ng /Flags 6 /FontBBox [0 -200 1000'
    b' 900] /ItalicAngle 0 /Ascent 900 /'
    b'Descent -200 /CapHeight 700 /StemV'
    b' 80 >>\nendobj\n6 0 obj\n<< /Type /Pa'
    b'ge /Parent 2 0 R /MediaBox [0 0 61'
    b'2 792] /Resources << /Font << /F1 '
    b'3 0 R >> >> /Contents 7 0 R >>\nend'
    b'obj\n7 0 obj\n<< /Length 83 >>\nstrea'
    b'm\nBT /F1 12 Tf 72 700 Td <98107B97'
    b'5BE967E567038B707D009304572890314E'
    b'098209884C> Tj ET\nendstream\nendobj'
    b'\nxref\n0 8\n0000000000 65535 f \n0000'
    b'000015 00000 n \n0000000064 00000 n'
    b' \n0000000121 00000 n \n0000000243 0'
    b'0000 n \n0000000423 00000 n \n000000'
    b'0592 00000 n \n0000000718 00000 n \n'
    b'trailer\n<< /Size 8 /Root 1 0 R >>\n'
    b'startxref\n851\n%%EOF\n'
)
