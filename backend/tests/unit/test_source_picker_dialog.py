"""選擇視窗的 Win32 層(import-source-picker D1、D8)。

🔴 本檔 MUST NOT 呼叫 `Show`:只建立與設定物件。真視窗只經 tools/check_source_picker.py 的隱藏桌面。
"""

import ctypes
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.services.source_picker import dialog

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 有選擇視窗")


@pytest.fixture(autouse=True)
def never_show(monkeypatch: pytest.MonkeyPatch) -> None:
    """第二道保險:本檔任何路徑走到 `Show` 都先失敗。"""

    def refuse(*args: object) -> None:
        raise AssertionError("不得呼叫 Show")

    monkeypatch.setattr(dialog, "_show", refuse, raising=False)


def test_the_forbid_fixture_is_in_effect() -> None:
    with pytest.raises(AssertionError, match="測試中不得開真的選擇視窗"):
        dialog.run(dialog.DialogSpec("documents", "files"))


def test_filters_and_titles() -> None:
    assert dialog.filter_pattern("documents") == "*.pdf;*.docx;*.txt;*.md"
    assert dialog.filter_pattern("recordings") == "*.audio.mp3;*.polished.srt;*.polished.txt"
    assert dialog.TITLES == {
        ("documents", "files"): "選擇要匯入的文件",
        ("documents", "folder"): "選擇文件所在的資料夾",
        ("recordings", "files"): "選擇要匯入的錄音",
        ("recordings", "folder"): "選擇錄音所在的資料夾",
    }


def test_initial_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"x")
    monkeypatch.chdir(tmp_path.parent)
    assert dialog.initial_folder(str(tmp_path)) == str(tmp_path)
    assert dialog.initial_folder(str(file)) == str(tmp_path)
    assert dialog.initial_folder(str(tmp_path / "gone")) is None
    assert dialog.initial_folder(str(tmp_path / "gone" / "a.pdf")) is None  # 不往上層找
    assert dialog.initial_folder(tmp_path.name) is None  # 相對路徑即使存在也不用
    assert dialog.initial_folder("") is None
    assert dialog.initial_folder("D:\\a\0b") is None


@pytest.mark.parametrize("wrap", ['"{}"', '  "{}"  ', '" {} "', "  {}  "])
def test_initial_folder_strips_quotes_like_the_scan_endpoints(tmp_path: Path, wrap: str) -> None:
    """舊版記下的是使用者貼上的原樣字串(常帶成對雙引號)。"""
    file = tmp_path / "a.pdf"
    file.write_bytes(b"x")
    assert dialog.initial_folder(wrap.format(tmp_path)) == str(tmp_path)
    assert dialog.initial_folder(wrap.format(file)) == str(tmp_path)


@windows_only
def test_check_creates_both_dialogs_without_showing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real = dialog._configure

    def spy(pointer: Any, spec: dialog.DialogSpec) -> None:
        seen.append(spec.mode)
        real(pointer, spec)

    monkeypatch.setattr(dialog, "_configure", spy)
    dialog.check()
    assert seen == ["files", "folder"]


@windows_only
def test_check_fails_when_the_dialog_cannot_be_created(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dialog, "_CLSID_FILE_OPEN_DIALOG", "{00000000-1111-2222-3333-444444444444}")
    with pytest.raises(dialog.DialogError, match=r"CoCreateInstance failed \(HRESULT 0x80040154\)"):
        dialog.check()


def _on_thread(work: Callable[[], None]) -> None:
    failures: list[BaseException] = []

    def run() -> None:
        try:
            work()
        except BaseException as exc:  # noqa: BLE001
            failures.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout=30)
    assert not thread.is_alive()
    if failures:
        raise failures[0]


@windows_only
@pytest.mark.parametrize("initial", ["folder", "file"])
def test_the_initial_folder_is_set_on_the_dialog(tmp_path: Path, initial: str) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"x")
    raw = str(tmp_path if initial == "folder" else file)
    found: list[str] = []

    def read_back(pointer: Any) -> None:
        item = ctypes.c_void_p()
        get_folder = dialog._method(pointer, 13, ctypes.POINTER(ctypes.c_void_p))  # GetFolder
        dialog._checked(get_folder(ctypes.byref(item)), "GetFolder")
        try:
            found.append(dialog._path_of(item))
        finally:
            dialog._release(item)

    def work() -> None:
        dialog._with_dialog(dialog.DialogSpec("recordings", "folder", raw), read_back)

    _on_thread(work)
    assert [Path(p).resolve() for p in found] == [tmp_path.resolve()]
