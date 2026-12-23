"""更新主程式保留元件(ocr-component design D14):取 `update.bat` 真正的 robocopy 那一行,只對暫存資料夾執行。

🔴 MUST NOT 執行整支 update.bat:它會 taskkill 使用者正在用的程式。
"""

import subprocess
import sys
from pathlib import Path

import pytest

UPDATE_BAT = Path(__file__).resolve().parents[3] / "release" / "update.bat"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="robocopy 只在 Windows")


def _copy_line() -> str:
    lines = UPDATE_BAT.read_text(encoding="ascii").splitlines()
    found = [line for line in lines if line.startswith("robocopy ")]
    assert len(found) == 1, "update.bat 裡應該恰好有一行 robocopy"
    line = found[0]
    # 只執行得了複製本身:來源與目的地是這兩個變數,沒有串接其他指令。
    assert line.startswith('robocopy "%STAGE%" "%INSTALL_DIR%" ') and "&" not in line
    assert line.count("%") == 4
    return line


def _write(root: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


COMPONENT = {
    "pkb-ocr.exe": b"component",
    "component.json": b"{}",
    "licenses/rapidocr/LICENSE": b"license",
}


OLD_APP = {"PersonalKB.exe": b"old", "_internal/_version.txt": b"1.0.0"}
NEW_APP = {"PersonalKB.exe": b"new program", "_internal/_version.txt": b"2.0.0-rc.1"}


def _update(tmp_path: Path, line: str) -> Path:
    """擺出「已安裝元件的舊版」與「解開的新版」,執行複製那一行;回傳安裝資料夾。"""
    stage, install = tmp_path / "stage", tmp_path / "install"
    # 🔴 新舊大小 MUST 不同:robocopy 會略過大小與修改時間都相同的檔,那樣「有沒有真的複製」就看時鐘的運氣。
    _write(stage, NEW_APP)
    _write(install, OLD_APP)
    _write(install / "ocr", COMPONENT)
    script = tmp_path / "copy.cmd"
    script.write_text(
        "@echo off\n"
        f'set "STAGE={stage}"\n'
        f'set "INSTALL_DIR={install}"\n'
        f"{line}\n"
        "exit /b %errorlevel%\n",
        encoding="mbcs",
        newline="\r\n",
    )
    done = subprocess.run(["cmd", "/c", str(script)], capture_output=True, timeout=60)
    assert done.returncode < 8, done.returncode  # robocopy:0 到 7 是成功
    for name, data in NEW_APP.items():
        assert (install / name).read_bytes() == data, name  # 錨點:真的複製了
    return install


def test_updating_the_app_leaves_the_component_in_place(tmp_path: Path) -> None:
    install = _update(tmp_path, _copy_line())
    assert _tree(install / "ocr") == COMPONENT
