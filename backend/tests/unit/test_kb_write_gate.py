"""掃描式守門:知識庫的寫檔呼叫只能出現在白名單的檔案裡(design D9)。

做法:以 `ast` 解析 `backend/app/**/*.py` 與 `backend/__main__.py`(註解與字串天然不算),
找出「寫檔呼叫形狀」,白名單以外的檔案只要出現一個就失敗,訊息列出 `檔案:行號 形狀`。

形狀:
- `os.` / `shutil.` 的 rename、renames、replace、remove、unlink、rmdir、removedirs、mkdir、makedirs、
  utime、truncate、link、symlink;`shutil` 的任何函式;`from os import …` / `from shutil import …` 匯入這些名稱。
- 方法呼叫 `.write_text`、`.write_bytes`、`.unlink`、`.rmdir`、`.mkdir`、`.touch`、`.rename`、
  `.symlink_to`、`.hardlink_to`;`.replace(x)` 只有一個位置參數時(`Path.replace`;`str.replace` 至少兩個)。
- `open(...)` / `.open(...)`:mode 不是只含 r、b、t 的字串常數(含 w、a、x、+,或 mode 不是常數)。
- numpy(design D13):`np.save`、`np.savez`、`np.savez_compressed`(`np` 為 `import numpy` 或 `import numpy as X` 的名稱;
  `from numpy import save…` 在匯入那一行判違規);方法 `.tofile(...)`;`.dump(x)` 只有一個位置參數時(`ndarray.dump(file)`;
  `json.dump(obj, fp)`、`pickle.dump(obj, fp)` 至少兩個)。這些是第三方函式,原本的形狀清單看不到。

白名單(檔案 → 理由):
- `app/services/library/kb_files.py`:知識庫唯一的寫入點。
- `app/db_snapshots.py`:資料庫快照,寫執行期資料目錄(不在知識庫)。
- `app/startup_checks.py`:資料目錄可寫探針(寫完即刪,不在知識庫)。
- `app/services/index/vector_store.py`:`.index` 向量檔的唯一寫入點(整個資料夾換名的協定,與 kb_files 的角色檔協定不同;
  執行期檢查是「目的地必須在 `kb_root()/.index` 內」,範圍比 kb_files 更窄)。
- `app/services/components/component_files.py`:選用元件三個資料夾(`ocr`、`ocr-work`、`ocr-old`)的唯一寫入點,
  在執行期資料目錄、不在知識庫;執行期檢查是「目的地必須在這三個資料夾內」。

錨點:守門先斷言白名單的 kb_files.py 被掃到、且其中找得到 `rename` 形狀與寫入模式的 `open`;
再斷言 vector_store.py 被掃到、且找得到寫入模式的 `open` 與 `os.replace`;
再斷言 component_files.py 被掃到、且找得到寫入模式的 `open`、`os.rename` 與 `shutil.rmtree`;
找不到就失敗——證明掃描真的看得到寫檔呼叫,再判斷白名單外有沒有。

模組別名:每個檔案先收集 `import os as X`、`import shutil as X` 的 X,一併當作 `os`、`shutil` 判定;
`from os import remove as r` 在匯入那一行就以原名判違規。

射程(看不到的):`tempfile` 等其他模組的寫檔、`__import__("os")`、`importlib.import_module`、動態呼叫(`getattr(os, "re" + "name")`)、第三方函式庫內部的寫檔、純別名傳遞
(`r = os.rename; r(a, b)` 的呼叫那一步;賦值那一步是屬性存取、不是呼叫,不算)。
SQLite 寫入走資料庫驅動,不在範圍。執行期的「目的地必須在知識庫內」檢查在 kb_files 的 `_require_inside`。
"""

import ast
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

KB_FILES = "app/services/library/kb_files.py"
VECTOR_STORE = "app/services/index/vector_store.py"
COMPONENT_FILES = "app/services/components/component_files.py"
ALLOWLIST: dict[str, str] = {
    KB_FILES: "知識庫唯一的寫入點",
    VECTOR_STORE: ".index 向量檔的唯一寫入點",
    COMPONENT_FILES: "選用元件資料夾的唯一寫入點,寫執行期資料目錄",
    "app/db_snapshots.py": "資料庫快照,寫執行期資料目錄",
    "app/startup_checks.py": "資料目錄可寫探針,寫完即刪",
}

OS_WRITE_FUNCS = frozenset(
    {
        "rename", "renames", "replace", "remove", "unlink", "rmdir", "removedirs",
        "mkdir", "makedirs", "utime", "truncate", "link", "symlink",
    }
)  # fmt: skip
WRITE_METHODS = frozenset(
    {
        "write_text", "write_bytes", "unlink", "rmdir", "mkdir", "touch", "rename",
        "symlink_to", "hardlink_to", "tofile",
    }
)  # fmt: skip
NUMPY_WRITE_FUNCS = frozenset({"save", "savez", "savez_compressed"})
READ_ONLY_MODE_CHARS = frozenset("rbt")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    shape: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line} {self.shape}"


def _open_mode_is_write(call: ast.Call, *, is_method: bool) -> bool:
    mode: ast.expr | None = None
    for keyword in call.keywords:
        if keyword.arg == "mode":
            mode = keyword.value
    position = 0 if is_method else 1
    if mode is None and len(call.args) > position:
        mode = call.args[position]
    if mode is None:
        return False  # 預設模式是唯讀
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return not set(mode.value) <= READ_ONLY_MODE_CHARS
    return True  # mode 不是字串常數:無法證明唯讀


def _module_aliases(tree: ast.AST) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """該檔案裡綁到 `os`、`shutil`、`numpy` 模組的名稱(`import os as _o` 的 `_o`);本名一律算,`np` 也算。"""
    os_names = {"os"}
    shutil_names = {"shutil"}
    numpy_names = {"numpy", "np"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os" and alias.asname:
                    os_names.add(alias.asname)
                elif alias.name == "shutil" and alias.asname:
                    shutil_names.add(alias.asname)
                elif alias.name == "numpy" and alias.asname:
                    numpy_names.add(alias.asname)
    return frozenset(os_names), frozenset(shutil_names), frozenset(numpy_names)


def _classify_module_call(
    func: ast.Attribute,
    os_names: frozenset[str],
    shutil_names: frozenset[str],
    numpy_names: frozenset[str],
) -> str | None:
    """`os.xxx(...)`、`shutil.xxx(...)`、`np.save(...)` 這類「模組名.函式」的形狀。"""
    receiver = func.value
    if not isinstance(receiver, ast.Name):
        return None
    if receiver.id in shutil_names:
        return f"shutil.{func.attr}"
    if receiver.id in os_names and func.attr in OS_WRITE_FUNCS:
        return f"os.{func.attr}"
    if receiver.id in numpy_names and func.attr in NUMPY_WRITE_FUNCS:
        return f"numpy.{func.attr}"
    return None


def _classify(
    call: ast.Call,
    os_names: frozenset[str],
    shutil_names: frozenset[str],
    numpy_names: frozenset[str],
) -> str | None:
    func = call.func
    if isinstance(func, ast.Name):
        if func.id == "open" and _open_mode_is_write(call, is_method=False):
            return "open(write mode)"
        return None
    if not isinstance(func, ast.Attribute):
        return None
    module_shape = _classify_module_call(func, os_names, shutil_names, numpy_names)
    if module_shape is not None:
        return module_shape
    if func.attr in WRITE_METHODS:
        return f".{func.attr}()"
    if func.attr == "replace" and len(call.args) == 1 and not call.keywords:
        return ".replace(target)"
    if func.attr == "dump" and len(call.args) == 1 and not call.keywords:
        return ".dump(file)"
    if func.attr == "open" and _open_mode_is_write(call, is_method=True):
        return ".open(write mode)"
    return None


def scan_source(source: str, filename: str) -> list[Finding]:
    findings: list[Finding] = []
    tree = ast.parse(source)
    os_names, shutil_names, numpy_names = _module_aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            shape = _classify(node, os_names, shutil_names, numpy_names)
            if shape is not None:
                findings.append(Finding(filename, node.lineno, shape))
        elif isinstance(node, ast.ImportFrom) and node.module in {"os", "shutil", "numpy"}:
            for alias in node.names:
                risky = {"os": OS_WRITE_FUNCS, "numpy": NUMPY_WRITE_FUNCS}.get(node.module)
                if risky is None or alias.name in risky:
                    findings.append(Finding(filename, node.lineno, f"from {node.module} import {alias.name}"))
    return sorted(findings, key=lambda f: f.line)


def scan_backend() -> list[Finding]:
    paths = [*sorted((BACKEND / "app").rglob("*.py")), BACKEND / "__main__.py"]
    findings: list[Finding] = []
    for path in paths:
        relative = path.relative_to(BACKEND).as_posix()
        findings.extend(scan_source(path.read_text(encoding="utf-8"), relative))
    return findings


def test_anchor_the_scan_sees_write_calls_in_kb_files() -> None:
    kb_findings = [f for f in scan_backend() if f.file == KB_FILES]
    shapes = {f.shape for f in kb_findings}
    assert shapes, f"{KB_FILES} 不存在或掃不到任何寫檔呼叫:掃描器沒有在看真的東西"
    assert any("rename" in shape for shape in shapes), f"{KB_FILES} 找不到 rename 形狀:{sorted(shapes)}"
    assert any(shape.endswith("open(write mode)") for shape in shapes), f"{KB_FILES} 找不到寫入模式的 open:{sorted(shapes)}"


def test_anchor_the_scan_sees_write_calls_in_vector_store() -> None:
    findings = [f for f in scan_backend() if f.file == VECTOR_STORE]
    shapes = {f.shape for f in findings}
    assert shapes, f"{VECTOR_STORE} 不存在或掃不到任何寫檔呼叫:掃描器沒有在看真的東西"
    assert any(shape.endswith("open(write mode)") for shape in shapes), f"{VECTOR_STORE} 找不到寫入模式的 open:{sorted(shapes)}"
    assert "os.replace" in shapes, f"{VECTOR_STORE} 找不到 os.replace:{sorted(shapes)}"


def test_anchor_the_scan_sees_write_calls_in_component_files() -> None:
    findings = [f for f in scan_backend() if f.file == COMPONENT_FILES]
    shapes = {f.shape for f in findings}
    assert shapes, f"{COMPONENT_FILES} 不存在或掃不到任何寫檔呼叫:掃描器沒有在看真的東西"
    assert any(shape.endswith("open(write mode)") for shape in shapes), f"{COMPONENT_FILES} 找不到寫入模式的 open:{sorted(shapes)}"
    assert "os.rename" in shapes and "shutil.rmtree" in shapes, f"{COMPONENT_FILES} 找不到 os.rename 或 rmtree:{sorted(shapes)}"


def test_no_write_call_outside_the_allowlist() -> None:
    violations = [f for f in scan_backend() if f.file not in ALLOWLIST]
    assert not violations, "知識庫寫入只能走 kb_files;白名單外出現寫檔呼叫:\n" + "\n".join(
        str(v) for v in violations
    )


# --- 掃描器本身的對照(字串層):它認得形狀,也不誤報註解與 str.replace ---


def test_scanner_flags_each_shape() -> None:
    source = (
        "import os, shutil\n"
        "from pathlib import Path\n"
        "os.rename(a, b)\n"
        "shutil.copy2(a, b)\n"
        "Path(p).write_text('x')\n"
        "p.replace(q)\n"
        "open(f, 'w')\n"
        "p.open('ab')\n"
        "open(f, mode)\n"
        "from os import remove\n"
    )
    shapes = [f.shape for f in scan_source(source, "x.py")]
    assert shapes == [
        "os.rename", "shutil.copy2", ".write_text()", ".replace(target)",
        "open(write mode)", ".open(write mode)", "open(write mode)", "from os import remove",
    ]  # fmt: skip


def test_scanner_ignores_comments_strings_reads_and_str_replace() -> None:
    source = (
        "# os.rename(a, b)\n"
        "text = 'os.rename(a, b)'\n"
        "open(f)\n"
        "open(f, 'rb')\n"
        "p.open('r', encoding='utf-8')\n"
        "'a'.replace('b', 'c')\n"
        "s.replace(old, new)\n"
    )
    assert scan_source(source, "x.py") == []


def test_scanner_flags_module_aliases() -> None:
    assert [f.shape for f in scan_source("import shutil as sh\nsh.copyfile(a, b)\n", "x.py")] == ["shutil.copyfile"]
    assert [f.shape for f in scan_source("import os as _o\n_o.remove(a)\n", "x.py")] == ["os.remove"]
    assert [f.shape for f in scan_source("from os import remove as r\n", "x.py")] == ["from os import remove"]
    # 別名不誤報:非寫入函式、無關名稱
    assert scan_source("import os as _o\n_o.getcwd()\nother.remove(a)\n", "x.py") == []


def test_scanner_flags_numpy_write_shapes() -> None:
    source = (
        "import numpy as np\n"
        "import numpy as xp\n"
        "np.save(p, a)\n"
        "xp.savez(p, a=a)\n"
        "numpy.savez_compressed(p, a=a)\n"
        "a.tofile(p)\n"
        "a.dump(p)\n"
        "from numpy import save\n"
    )
    shapes = [f.shape for f in scan_source(source, "x.py")]
    assert shapes == [
        "numpy.save", "numpy.savez", "numpy.savez_compressed", ".tofile()", ".dump(file)", "from numpy import save",
    ]  # fmt: skip


def test_scanner_does_not_flag_numpy_reads_or_two_argument_dump() -> None:
    source = (
        "import numpy as np\n"
        "import json, pickle\n"
        "np.load(p)\n"
        "np.zeros(3)\n"
        "json.dump(obj, fp)\n"
        "pickle.dump(obj, fp)\n"
        "from numpy import load\n"
        "other.save(p)\n"
    )
    assert scan_source(source, "x.py") == []
