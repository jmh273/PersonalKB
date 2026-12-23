"""元件的唯一寫檔點(design D7、D9):安全解壓、換位、移除、啟動回復。"""

import contextlib
import os
import shutil
import stat
import zipfile
from pathlib import Path

import pytest

from app.services.components import component_files
from app.version import DATA_DIR_ENV


@pytest.fixture(autouse=True)
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    root = tmp_path / "a" / "data"
    root.mkdir(parents=True)
    monkeypatch.setenv(DATA_DIR_ENV, str(root))
    monkeypatch.setattr(component_files, "RETRY_DELAY_S", 0.0)
    return root


def _files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def _zip(tmp_path: Path, entries: list[tuple[str | zipfile.ZipInfo, bytes]]) -> Path:
    path = tmp_path / "in.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return path


def _raw_name(name: str) -> zipfile.ZipInfo:
    """`ZipInfo()` 會把反斜線換掉、把 NUL 之後截掉;建好後再改,原樣寫進 zip。"""
    info = zipfile.ZipInfo("placeholder")
    info.filename = name
    return info


def _link(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


def test_normal_zip_is_extracted(tmp_path: Path) -> None:
    archive = _zip(tmp_path, [("ocr/", b""), ("ocr/pkb-ocr.exe", b"exe"), ("ocr/sub/中文.txt", b"x")])
    component_files.prepare_work()
    folder = component_files.extract(archive)
    assert folder == component_files.work_dir() / "unpacked" / "ocr"
    assert _files(folder) == ["pkb-ocr.exe", "sub/中文.txt"]
    assert (folder / "sub" / "中文.txt").read_bytes() == b"x"


@pytest.mark.parametrize(
    "bad",
    [
        "ocr/../../evil.txt",
        "../evil.txt",
        "ocr/./evil.txt",
        "ocr//evil.txt",
        "/ocr/evil.txt",
        "C:/evil.txt",
        _raw_name("ocr\\..\\..\\evil.txt"),
        "ocr/a.txt:stream",
        "evil.txt",
        "OCR/evil.txt",
        "other/evil.txt",
        "ocr",
        "ocr/nul",
        "ocr/COM1.txt",
        "ocr/aux .dat",
        "ocr/dir./evil.txt",
        "ocr/evil.txt ",
        "ocr/bad?.txt",
        _link("ocr/link"),
    ],
    ids=lambda bad: repr(bad if isinstance(bad, str) else bad.filename),
)
def test_one_bad_entry_rejects_the_whole_zip(
    tmp_path: Path, data_dir: Path, bad: str | zipfile.ZipInfo
) -> None:
    archive = _zip(tmp_path, [("ocr/good.txt", b"ok"), (bad, b"evil")])
    component_files.prepare_work()
    with pytest.raises(component_files.UnsafeArchiveError):
        component_files.extract(archive)
    assert _files(tmp_path) == ["in.zip"]
    assert not (component_files.work_dir() / "unpacked").exists()


@pytest.mark.parametrize("second", ["ocr/a.txt", "ocr/A.TXT"])
def test_duplicate_names_are_rejected(tmp_path: Path, second: str) -> None:
    expected = pytest.warns(UserWarning) if second == "ocr/a.txt" else contextlib.nullcontext()
    with expected:  # zipfile 寫入完全相同的名稱時會警告
        archive = _zip(tmp_path, [("ocr/a.txt", b"1"), (second, b"2")])
    component_files.prepare_work()
    with pytest.raises(component_files.UnsafeArchiveError):
        component_files.extract(archive)


def test_too_many_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(component_files, "MAX_ENTRIES", 3)
    archive = _zip(tmp_path, [(f"ocr/{i}", b"x") for i in range(4)])
    component_files.prepare_work()
    with pytest.raises(component_files.UnsafeArchiveError):
        component_files.extract(archive)
    assert _files(tmp_path) == ["in.zip"]


def test_zip_bomb_stops_at_the_limit_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(component_files, "MAX_TOTAL_BYTES", 1000)
    archive = _zip(tmp_path, [("ocr/small", b"x" * 10), ("ocr/bomb", b"\0" * 5_000_000)])
    component_files.prepare_work()
    with pytest.raises(component_files.UnsafeArchiveError):
        component_files.extract(archive)
    assert _files(tmp_path) == ["in.zip"]


def test_not_a_zip_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "in.zip").write_bytes(b"<html>not a zip</html>")
    component_files.prepare_work()
    with pytest.raises(component_files.UnsafeArchiveError):
        component_files.extract(tmp_path / "in.zip")


def test_cancel_between_entries(tmp_path: Path) -> None:
    archive = _zip(tmp_path, [("ocr/one", b"1"), ("ocr/two", b"2")])
    component_files.prepare_work()
    answers = iter([False, True])
    with pytest.raises(component_files.ExtractCancelled):
        component_files.extract(archive, should_cancel=lambda: next(answers))
    assert _files(tmp_path) == ["in.zip"]


def _put(folder: Path, marker: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "marker").write_text(marker, encoding="utf-8")
    return folder


def _marker(folder: Path) -> str:
    return (folder / "marker").read_text(encoding="utf-8")


def _new_unpacked() -> Path:
    return _put(component_files.work_dir() / "unpacked" / "ocr", "new")


def test_swap_replaces_and_cleans_up(data_dir: Path) -> None:
    _put(data_dir / "ocr", "old")
    component_files.swap_in(_new_unpacked())
    assert _files(data_dir) == ["ocr/marker"]
    assert _marker(data_dir / "ocr") == "new"


def test_swap_second_step_failure_restores_the_old_one(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _put(data_dir / "ocr", "old")
    new = _new_unpacked()
    real = os.rename

    def fail_for_new(src: Path, dst: Path) -> None:
        if Path(src) == new:
            raise OSError("disk says no")
        real(src, dst)

    monkeypatch.setattr(os, "rename", fail_for_new)
    with pytest.raises(OSError, match="disk says no"):
        component_files.swap_in(new)
    assert _marker(data_dir / "ocr") == "old"
    assert not (data_dir / "ocr-old").exists()


def _locked(monkeypatch: pytest.MonkeyPatch, times: int) -> list[int]:
    calls: list[int] = []
    real = os.rename

    def rename(src: Path, dst: Path) -> None:
        calls.append(1)
        if len(calls) <= times:
            raise PermissionError("in use")
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    return calls


def test_rename_is_retried_while_the_folder_is_busy(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _put(data_dir / "ocr", "old")
    calls = _locked(monkeypatch, 3)
    component_files.remove_installed()
    assert len(calls) == 4
    assert _files(data_dir) == []


def test_busy_remove_gives_up_after_ten_tries_and_keeps_the_component(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _put(data_dir / "ocr", "old")
    calls = _locked(monkeypatch, 1000)
    with pytest.raises(component_files.ComponentBusyError):
        component_files.remove_installed()
    assert len(calls) == 10
    assert _marker(data_dir / "ocr") == "old"


@pytest.mark.parametrize(
    ("has_new", "has_old", "expected"),
    [(False, True, "old"), (True, True, "new"), (True, False, "new"), (False, False, None)],
)
def test_startup_recovery_table(data_dir: Path, has_new: bool, has_old: bool, expected: str | None) -> None:
    if has_new:
        _put(data_dir / "ocr", "new")
    if has_old:
        _put(data_dir / "ocr-old", "old")
    _put(data_dir / "ocr-work" / "unpacked", "leftover")
    assert component_files.recover() == []
    assert not (data_dir / "ocr-old").exists()
    assert not (data_dir / "ocr-work").exists()
    if expected is None:
        assert not (data_dir / "ocr").exists()
    else:
        assert _marker(data_dir / "ocr") == expected


def test_destinations_outside_the_three_folders_are_refused(tmp_path: Path, data_dir: Path) -> None:
    outside = _put(tmp_path / "elsewhere", "mine")
    with pytest.raises(component_files.OutsideComponentError):
        component_files.swap_in(outside)
    with pytest.raises(component_files.OutsideComponentError):
        component_files._remove_tree(data_dir / "ocr" / ".." / "keep")
    assert _marker(outside) == "mine"


# --- 中斷點掃描(design D7、D14) ---


class _Died(OSError):
    """第 N 步起行程已死:之後的檔案操作(含還原)全部做不成。"""


class _Death:
    """讓 `os.rename`、`os.makedirs`、`shutil.rmtree` 從第 N 次起失敗;刪除在刪掉一個檔後才中斷。"""

    def __init__(self, at: int) -> None:
        self.at = at
        self.count = 0

    def install(self, patch: pytest.MonkeyPatch) -> None:
        real_rename, real_makedirs, real_rmtree = os.rename, os.makedirs, shutil.rmtree

        def rename(source: Path, target: Path) -> None:
            self._step()
            real_rename(source, target)

        def makedirs(path: Path, exist_ok: bool = False) -> None:
            self._step()
            real_makedirs(path, exist_ok=exist_ok)

        def rmtree(path: Path, ignore_errors: bool = False) -> None:
            self.count += 1
            if self.count == self.at:
                files = sorted(p for p in Path(path).rglob("*") if p.is_file())
                if files:
                    files[0].unlink()
            if self.count >= self.at:
                raise _Died(f"died at step {self.count}")
            real_rmtree(path, ignore_errors=ignore_errors)

        patch.setattr(os, "rename", rename)
        patch.setattr(os, "makedirs", makedirs)
        patch.setattr(shutil, "rmtree", rmtree)

    def _step(self) -> None:
        self.count += 1
        if self.count >= self.at:
            raise _Died(f"died at step {self.count}")


def _version(folder: Path, name: str) -> dict[str, str]:
    content = {"a.bin": name, "b.bin": name, "sub/c.bin": name}
    for relative, text in content.items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_text(text, encoding="utf-8")
    return content


def _read_tree(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
        for p in folder.rglob("*")
        if p.is_file()
    }


@pytest.mark.parametrize(
    ("operation", "installed", "leftover"),
    [
        ("swap", True, False),
        ("swap", True, True),
        ("swap", False, False),
        ("swap", False, True),
        ("remove", True, False),
        ("remove", True, True),
    ],
)
def test_dying_at_any_step_never_leaves_a_partial_component(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, operation: str, installed: bool, leftover: bool
) -> None:
    target = data_dir / "ocr"
    for at in range(1, 30):
        for name in ("ocr", "ocr-old", "ocr-work"):
            shutil.rmtree(data_dir / name, ignore_errors=True)
        current = _version(target, "current") if installed else None
        stale = _version(data_dir / "ocr-old", "stale") if leftover else None
        new = _version(component_files.work_dir() / "unpacked" / "ocr", "new")
        death = _Death(at)
        with monkeypatch.context() as patch:
            death.install(patch)
            try:
                if operation == "swap":
                    component_files.swap_in(component_files.work_dir() / "unpacked" / "ocr")
                else:
                    component_files.remove_installed()
            except (_Died, component_files.ComponentBusyError):
                pass
        removed = not target.exists()
        assert component_files.recover() == [], f"N={at}"
        assert not (data_dir / "ocr-old").exists(), f"N={at}"
        assert not (data_dir / "ocr-work").exists(), f"N={at}"
        found = _read_tree(target) if target.exists() else None
        if operation == "remove":
            allowed = [None] if removed else [current]
        elif installed:
            allowed = [current, new]
        else:
            allowed = [None, new, stale] if leftover else [None, new]
        assert found in allowed, f"N={at}: {found}"
        if death.count < at:  # 這個 N 沒有打到任何一步:整個操作做完了
            assert found == (new if operation == "swap" else None)
            return
    pytest.fail("掃描沒有走到操作做完")


def test_interrupted_cleanup_after_a_swap_then_removal_stays_removed(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _version(data_dir / "ocr", "current")
    new = _version(component_files.work_dir() / "unpacked" / "ocr", "new")
    real = shutil.rmtree

    def die_once_the_new_one_is_in_place(path: Path, ignore_errors: bool = False) -> None:
        if (data_dir / "ocr" / "a.bin").read_text(encoding="utf-8") == "new":
            files = sorted(p for p in Path(path).rglob("*") if p.is_file())
            files[0].unlink()
            raise _Died("died while deleting the old version")
        real(path, ignore_errors=ignore_errors)

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", die_once_the_new_one_is_in_place)
        with contextlib.suppress(_Died):
            component_files.swap_in(component_files.work_dir() / "unpacked" / "ocr")
    component_files.recover()
    assert _read_tree(data_dir / "ocr") == new
    component_files.remove_installed()
    component_files.recover()
    assert not (data_dir / "ocr").exists()


def test_failing_to_discard_the_old_version_does_not_fail_the_swap(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _put(data_dir / "ocr", "old")
    new = _new_unpacked()
    real = os.rename

    def keep_old(source: Path, target: Path) -> None:
        if Path(source) == data_dir / "ocr-old":
            raise PermissionError("in use")
        real(source, target)

    monkeypatch.setattr(os, "rename", keep_old)
    component_files.swap_in(new)
    assert _marker(data_dir / "ocr") == "new"
    assert "ocr-old" in capsys.readouterr().err
    assert _marker(data_dir / "ocr-old") == "old"  # 完整地留著,下次啟動丟掉


def test_a_complete_old_version_is_kept_while_nothing_is_installed(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _put(data_dir / "ocr-old", "old")
    new = _new_unpacked()

    def fail(source: Path, target: Path) -> None:
        raise OSError("disk says no")

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", fail)
        with pytest.raises(OSError, match="disk says no"):
            component_files.swap_in(new)
    assert _marker(data_dir / "ocr-old") == "old"
