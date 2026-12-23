"""掃描式守門「元件只從頁籤下載」的後端半邊(design D14)。

`installer.start_download` 是唯一會為元件連外的入口。以 `ast` 掃 `backend/app/**` 與 `__main__.py`:
任何對這個名稱的取用(呼叫、當回呼傳遞、`from … import`)只准出現在 `app/routers/components.py`。

錨點:先斷言那裡的呼叫被掃到(且定義它的 installer.py 還在),再判斷別處有沒有。
射程(看不到的):`getattr(installer, "start_" + "download")` 這類動態呼叫、`importlib`、
繞過本函式直接呼叫私有的 `installer._run` / `_download`(後者另由本檔的第二條掃描擋下)。
"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
ENTRY = "start_download"
PRIVATE = frozenset({"_run", "_install", "_download"})
ALLOWED = "app/routers/components.py"
INSTALLER = "app/services/components/installer.py"


def _uses(source: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id == ENTRY:
            found.append((node.lineno, ENTRY))
        elif isinstance(node, ast.Attribute) and node.attr == ENTRY:
            found.append((node.lineno, ENTRY))
        elif isinstance(node, ast.ImportFrom):
            found += [(node.lineno, f"import {a.name}") for a in node.names if a.name == ENTRY]
        elif (
            isinstance(node, ast.Attribute)
            and node.attr in PRIVATE
            and isinstance(node.value, ast.Name)
            and node.value.id == "installer"
        ):
            found.append((node.lineno, f"installer.{node.attr}"))
    return found


def _scan() -> dict[str, list[tuple[int, str]]]:
    paths = [*sorted((BACKEND / "app").rglob("*.py")), BACKEND / "__main__.py"]
    found = {
        path.relative_to(BACKEND).as_posix(): _uses(path.read_text(encoding="utf-8"))
        for path in paths
    }
    return {name: uses for name, uses in found.items() if uses}


def test_anchor_the_scan_sees_the_one_legitimate_call() -> None:
    tree = ast.parse((BACKEND / INSTALLER).read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.FunctionDef) and n.name == ENTRY for n in tree.body), "入口改名了"
    assert [shape for _, shape in _scan().get(ALLOWED, [])] == [ENTRY], f"{ALLOWED} 掃不到那一次呼叫"


def test_only_the_components_router_starts_a_download() -> None:
    violations = [
        f"{name}:{line} {shape}"
        for name, uses in _scan().items()
        if name != ALLOWED
        for line, shape in uses
    ]
    assert not violations, "元件只能由使用者在「元件」頁籤觸發下載:\n" + "\n".join(violations)


def test_scanner_flags_each_shape() -> None:
    source = (
        "from app.services.components.installer import start_download\n"
        "installer.start_download()\n"
        "schedule(installer.start_download)\n"
        "start_download()\n"
        "installer._download(pin)\n"
        "# installer.start_download()\n"
        "text = 'start_download()'\n"
    )
    assert sorted(_uses(source)) == [
        (1, "import start_download"),
        (2, "start_download"),
        (3, "start_download"),
        (4, "start_download"),
        (5, "installer._download"),
    ]
