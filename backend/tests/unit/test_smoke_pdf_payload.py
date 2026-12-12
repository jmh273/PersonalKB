"""冒煙腳本內嵌的 PDF 與常數同源(design D11):兩份漂移時,打包版冒煙驗的就不是自測驗的那份。"""

import base64
import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "smoke_windows.ps1"


def _script_text() -> str:
    return SCRIPT.read_text(encoding="ascii")


def test_embedded_base64_decodes_to_the_selftest_pdf() -> None:
    from app.services.documents.selftest_pdf import SELFTEST_PDF

    text = _script_text()
    block = text.split("# BEGIN SMOKE PDF", 1)[1].split("# END SMOKE PDF", 1)[0]
    b64_lines = [ln.strip() for ln in block.splitlines() if re.fullmatch(r"[A-Za-z0-9+/=]{20,}", ln.strip())]
    assert b64_lines and all(len(ln) <= 76 for ln in b64_lines)
    assert base64.b64decode("".join(b64_lines)) == SELFTEST_PDF


def test_embedded_code_points_spell_the_expected_text() -> None:
    match = re.search(r"\$SmokePdfCodePoints = @\(([^)]*)\)", _script_text())
    assert match is not None
    points = [int(token, 16) for token in re.findall(r"0x([0-9A-Fa-f]+)", match.group(1))]
    assert points == [ord(c) for c in "預算審查會議紀錄在週三舉行"]
