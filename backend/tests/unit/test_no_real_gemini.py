"""守門「測試不打真 API」(design D8)的第二半:只有 app/llm/transport.py 可以 import google.genai。

第一半在 tests/conftest.py 的 autouse fixture:經 `GeminiTransport` 建立用戶端會丟 AssertionError。
射程:那條路守不到「測試直接 import google.genai 自己建 Client」,所以這裡用 ast 掃 `app/` 與 `tests/`
的 import 補上(看不到的:`importlib.import_module("google.genai")`、字串 import)。
"""

import ast
from pathlib import Path

import pytest

from app.llm.transport import GeminiTransport

BACKEND = Path(__file__).resolve().parents[2]
ALLOWED = "app/llm/transport.py"


def imports_google_genai(source: str) -> list[int]:
    """`import google.genai[...]`、`from google import genai`、`from google.genai[...] import x` 的行號。"""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            if any(a.name == "google.genai" or a.name.startswith("google.genai.") for a in node.names):
                lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            module = node.module or ""
            if module == "google.genai" or module.startswith("google.genai."):
                lines.append(node.lineno)
            elif module == "google" and any(a.name == "genai" for a in node.names):
                lines.append(node.lineno)
    return lines


def scan() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    paths = [*sorted((BACKEND / "app").rglob("*.py")), *sorted((BACKEND / "tests").rglob("*.py"))]
    for path in paths:
        lines = imports_google_genai(path.read_text(encoding="utf-8"))
        if lines:
            found[path.relative_to(BACKEND).as_posix()] = lines
    return found


def test_anchor_the_scan_sees_the_import_in_transport() -> None:
    assert ALLOWED in scan(), f"{ALLOWED} 掃不到 google.genai 的 import:掃描器沒有在看真的東西"


def test_only_transport_imports_google_genai() -> None:
    others = {file: lines for file, lines in scan().items() if file != ALLOWED}
    assert not others, f"只有 {ALLOWED} 可以 import google.genai;其他檔案:{others}"


def test_scanner_recognizes_each_import_form() -> None:
    assert imports_google_genai("import google.genai\n") == [1]
    assert imports_google_genai("from google import genai\n") == [1]
    assert imports_google_genai("from google.genai import types\n") == [1]
    assert imports_google_genai("from google.genai.types import Part\n") == [1]
    assert imports_google_genai("import google.auth\nfrom google import auth\n") == []


async def test_real_transport_client_creation_is_refused_in_tests() -> None:
    with pytest.raises(AssertionError, match="測試中不得呼叫真 Gemini API"):
        await GeminiTransport().embed(api_key="x" * 39, model="m", texts=["a"], dims=768)
