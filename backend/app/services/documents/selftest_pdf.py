"""打包版自測用的中文 PDF 常數(design D13)。

內容:`tests/unit/pdf_fixture.py` 的 `cjk_identity_pdf("會議紀錄在週三審查預算")`(Type0、Identity-H、
ToUnicode CMap,字型不內嵌;Word「另存 PDF」類的常見形態)。以常數存放是因為 `tests/` 不進打包版。
產生方式(在 `backend/`):

    uv run python -c "from tests.unit.pdf_fixture import cjk_identity_pdf; print(cjk_identity_pdf('會議紀錄在週三審查預算'))"

`tests/unit/test_entrypoint.py` 會以夾具重新產生位元組、與這個常數比對相等,證明來源可重現。
"""

SELFTEST_TEXT = "會議紀錄在週三審查預算"

SELFTEST_PDF: bytes = (
    b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type '
    b'/Catalog /Pages 2 0 R >>\nendobj\n'
    b'2 0 obj\n<< /Type /Pages /Kids [7'
    b' 0 R] /Count 1 >>\nendobj\n3 0 obj'
    b'\n<< /Type /Font /Subtype /Type0 '
    b'/BaseFont /FixtureSans /Encoding'
    b' /Identity-H /DescendantFonts [4'
    b' 0 R] /ToUnicode 5 0 R >>\nendobj'
    b'\n4 0 obj\n<< /Type /Font /Subtype'
    b' /CIDFontType2 /BaseFont /Fixtur'
    b'eSans /CIDSystemInfo << /Registr'
    b'y (Adobe) /Ordering (Identity) /'
    b'Supplement 0 >> /FontDescriptor '
    b'6 0 R /DW 1000 >>\nendobj\n5 0 obj'
    b'\n<< /Length 478 >>\nstream\n/CIDIn'
    b'it /ProcSet findresource begin\n1'
    b'2 dict begin\nbegincmap\n/CIDSyste'
    b'mInfo << /Registry (Adobe) /Orde'
    b'ring (UCS) /Supplement 0 >> def\n'
    b'/CMapName /Adobe-Identity-UCS de'
    b'f\n/CMapType 2 def\n1 begincodespa'
    b'cerange\n<0000> <FFFF>\nendcodespa'
    b'cerange\n11 beginbfchar\n<0001> <6'
    b'703>\n<0002> <8B70>\n<0003> <7D00>'
    b'\n<0004> <9304>\n<0005> <5728>\n<00'
    b'06> <9031>\n<0007> <4E09>\n<0008> '
    b'<5BE9>\n<0009> <67E5>\n<000A> <981'
    b'0>\n<000B> <7B97>\nendbfchar\nendcm'
    b'ap\nCMapName currentdict /CMap de'
    b'fineresource pop\nend\nend\nendstre'
    b'am\nendobj\n6 0 obj\n<< /Type /Font'
    b'Descriptor /FontName /FixtureSan'
    b's /Flags 4 /FontBBox [0 -200 100'
    b'0 900] /ItalicAngle 0 /Ascent 90'
    b'0 /Descent -200 /CapHeight 700 /'
    b'StemV 80 >>\nendobj\n7 0 obj\n<< /T'
    b'ype /Page /Parent 2 0 R /MediaBo'
    b'x [0 0 612 792] /Resources << /F'
    b'ont << /F1 3 0 R >> >> /Contents'
    b' 8 0 R >>\nendobj\n8 0 obj\n<< /Len'
    b'gth 75 >>\nstream\nBT /F1 12 Tf 72'
    b' 700 Td <00010002000300040005000'
    b'6000700080009000A000B> Tj ET\nend'
    b'stream\nendobj\nxref\n0 9\n000000000'
    b'0 65535 f \n0000000015 00000 n \n0'
    b'000000064 00000 n \n0000000121 00'
    b'000 n \n0000000257 00000 n \n00000'
    b'00441 00000 n \n0000000970 00000 '
    b'n \n0000001139 00000 n \n000000126'
    b'5 00000 n \ntrailer\n<< /Size 9 /R'
    b'oot 1 0 R >>\nstartxref\n1390\n%%EO'
    b'F\n'
)
