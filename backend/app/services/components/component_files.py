"""🔴 元件資料夾的唯一寫檔模組(design D7、D9)。

三個資料夾都在執行期資料目錄下(打包版即 `PersonalKB.exe` 旁):`ocr`(正式位置)、`ocr-work`(下載、解壓與
待刪的 `removed-*`)、`ocr-old`(只在換位時暫放完整的舊版)。同一磁碟,改名才是原子的。

🔴 不變式:`ocr-old` 只會是不存在或完整的,啟動時看到它才能放心移回。做法是不在原地刪:要丟掉正式或舊的
資料夾,一律先改名到 `ocr-work\\removed-<亂數>` 再刪(`_discard`);刪到一半的殘骸只會出現在 `ocr-work`。

每個寫入原語進場先確認目的地在這三個資料夾之內。掃描式守門 `tests/unit/test_kb_write_gate.py`
把本檔列為白名單。
"""

import os
import shutil
import stat
import sys
import time
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

from app.version import runtime_path

INSTALL_DIR_NAME = "ocr"
WORK_DIR_NAME = "ocr-work"
OLD_DIR_NAME = "ocr-old"
ARCHIVE_ROOT = "ocr"  # zip 裡唯一准許的最上層資料夾

# 解壓上限(實測 241 MB、157 個),以實際寫出的位元組計,不信 zip 標頭。
MAX_TOTAL_BYTES = 600 * 1024 * 1024
MAX_ENTRIES = 2000
CHUNK_BYTES = 1024 * 1024

RETRY_DELAY_S = 0.5  # 改名遇到占用時的重試(防毒掃描剛解壓的檔很常見)
RETRY_COUNT = 10

_RESERVED = frozenset(
    {"con", "prn", "aux", "nul", "conin$", "conout$"}
    | {f"{stem}{digit}" for stem in ("com", "lpt") for digit in "0123456789¹²³"}
)
_FORBIDDEN_CHARS = frozenset('<>:"|?*\\') | {chr(code) for code in range(32)}


class UnsafeArchiveError(Exception):
    """zip 有任何一項不合規則:整份拒絕。"""


class ExtractCancelled(Exception):
    """解壓途中被取消。"""


class ComponentBusyError(Exception):
    """檔案被其他程式占用。"""


class OutsideComponentError(Exception):
    """寫入目的地不在元件的三個資料夾內。"""


def install_dir() -> Path:
    return runtime_path(INSTALL_DIR_NAME)


def work_dir() -> Path:
    return runtime_path(WORK_DIR_NAME)


def old_dir() -> Path:
    return runtime_path(OLD_DIR_NAME)


def download_path() -> Path:
    return work_dir() / "download.zip"


def _unpacked_dir() -> Path:
    return work_dir() / "unpacked"


def _inside(path: Path, root: Path) -> bool:
    inner = os.path.normcase(os.path.realpath(path))
    outer = os.path.normcase(os.path.realpath(root))
    return inner == outer or inner.startswith(outer + os.sep)


def _require_inside(path: Path) -> None:
    if not any(_inside(path, root) for root in (install_dir(), work_dir(), old_dir())):
        raise OutsideComponentError(f"拒絕寫入元件資料夾以外的路徑:{path}")


def _make_dirs(path: Path) -> None:
    _require_inside(path)
    os.makedirs(path, exist_ok=True)


def _remove_tree(path: Path) -> None:
    """盡量刪;刪不掉的留給下次啟動回復。"""
    _require_inside(path)
    shutil.rmtree(path, ignore_errors=True)


def _open_for_write(path: Path) -> IO[bytes]:
    _require_inside(path)
    return open(path, "wb")


def _rename(source: Path, target: Path) -> None:
    _require_inside(source)
    _require_inside(target)
    for attempt in range(1, RETRY_COUNT + 1):
        try:
            os.rename(source, target)
            return
        except PermissionError as exc:
            if attempt == RETRY_COUNT:
                raise ComponentBusyError(str(exc)) from exc
            time.sleep(RETRY_DELAY_S)


# --- 下載 ---


def free_bytes() -> int:
    """安裝位置所在磁碟的可用空間(放在本檔:掃描式守門把 `shutil.` 一律視為寫檔)。"""
    folder = work_dir().parent
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return shutil.disk_usage(folder).free


def prepare_work() -> None:
    _remove_tree(work_dir())
    _make_dirs(work_dir())


def open_download() -> IO[bytes]:
    return _open_for_write(download_path())


def clear_work() -> None:
    _remove_tree(work_dir())


# --- 安全解壓 ---


def _entry_parts(info: zipfile.ZipInfo) -> list[str]:
    """合格的項目回傳路徑各段;任何一條規則不符就丟 UnsafeArchiveError。"""
    name = info.orig_filename  # `filename` 在 Windows 上已把反斜線換掉、NUL 之後截掉
    kind = stat.S_IFMT(info.external_attr >> 16)
    if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise UnsafeArchiveError(f"link or special file: {name!r}")
    parts = name.removesuffix("/").split("/")
    for part in parts:
        if (
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or _FORBIDDEN_CHARS.intersection(part)
            or part.split(".")[0].rstrip(" ").lower() in _RESERVED
        ):
            raise UnsafeArchiveError(f"bad name: {name!r}")
    if parts[0] != ARCHIVE_ROOT or (len(parts) == 1 and not info.is_dir()):
        raise UnsafeArchiveError(f"outside {ARCHIVE_ROOT}/: {name!r}")
    return parts


def _checked_entries(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, list[str]]]:
    """寫任何檔案之前先把全部項目看完:有一個不合格就整份拒絕。"""
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UnsafeArchiveError(f"too many entries: {len(infos)}")
    seen: set[str] = set()
    entries: list[tuple[zipfile.ZipInfo, list[str]]] = []
    for info in infos:
        parts = _entry_parts(info)
        key = "/".join(parts).casefold()
        if key in seen:
            raise UnsafeArchiveError(f"duplicate name: {info.orig_filename!r}")
        seen.add(key)
        entries.append((info, parts))
    return entries


def _write_entry(archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path, written: int) -> int:
    _make_dirs(target.parent)
    with archive.open(info) as source, _open_for_write(target) as out:
        while chunk := source.read(CHUNK_BYTES):
            written += len(chunk)
            if written > MAX_TOTAL_BYTES:
                raise UnsafeArchiveError(f"unpacked size exceeds {MAX_TOTAL_BYTES}")
            out.write(chunk)
    return written


def _extract_all(source: Path, unpacked: Path, should_cancel: Callable[[], bool]) -> None:
    written = 0
    with zipfile.ZipFile(source) as archive:
        for info, parts in _checked_entries(archive):
            if should_cancel():
                raise ExtractCancelled
            target = unpacked.joinpath(*parts)
            if not _inside(target, unpacked):
                raise UnsafeArchiveError(f"escapes the work folder: {info.orig_filename!r}")
            if info.is_dir():
                _make_dirs(target)
            else:
                written = _write_entry(archive, info, target, written)


def extract(source: Path, *, should_cancel: Callable[[], bool] = lambda: False) -> Path:
    """解到 `ocr-work\\unpacked\\`,回傳其中的 `ocr` 資料夾;失敗時整個解壓結果刪掉。"""
    unpacked = _unpacked_dir()
    _remove_tree(unpacked)
    _make_dirs(unpacked)
    try:
        _extract_all(source, unpacked, should_cancel)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as exc:
        _remove_tree(unpacked)  # RuntimeError:加密的項目
        raise UnsafeArchiveError(str(exc)) from exc
    except BaseException:
        _remove_tree(unpacked)
        raise
    return unpacked / ARCHIVE_ROOT


# --- 換位、移除、回復 ---


def _discard(path: Path) -> None:
    """改名到 `ocr-work` 裡再刪。改名不成就丟錯、`path` 維持完整;刪不掉的留給下次啟動。"""
    _require_inside(path)
    _make_dirs(work_dir())
    trash = work_dir() / f"removed-{uuid.uuid4().hex[:8]}"
    _rename(path, trash)
    _remove_tree(trash)


def swap_in(new: Path) -> None:
    """`ocr` → `ocr-old`,`new` → `ocr`;第二步失敗就把舊的移回。"""
    _require_inside(new)
    target, old = install_dir(), old_dir()
    had_current = target.exists()
    if had_current:  # 沒有 `ocr` 時不動 `ocr-old`:它可能是唯一一份完整的舊版
        if old.exists():
            _discard(old)
        _rename(target, old)
    try:
        _rename(new, target)
    except BaseException:
        if had_current:
            _rename(old, target)
        raise
    if old.exists():
        try:
            _discard(old)
        except (OSError, ComponentBusyError) as exc:  # 新版已就位,不算安裝失敗
            print(f"[components] could not discard ocr-old: {exc!r}", file=sys.stderr)
    _remove_tree(work_dir())


def remove_installed() -> None:
    """改名不成(占用)時元件原封不動、仍可用。

    先處理殘留的 `ocr-old`:反過來的話,`ocr` 已移除而完整的舊版還在,下次啟動會把它移回來。
    """
    old = old_dir()
    if old.exists():
        _discard(old)
    _discard(install_dir())
    _remove_tree(work_dir())


def recover() -> list[str]:
    """啟動回復(design D7 的表)。回傳無法處理的說明(空 = 全部完成)。"""
    problems: list[str] = []
    target, old = install_dir(), old_dir()
    if old.exists():
        try:
            if target.exists():
                _discard(old)
            else:
                _rename(old, target)
        except (OSError, ComponentBusyError) as exc:
            problems.append(f"無法處理舊的元件資料夾:{exc}")
    _remove_tree(work_dir())
    return problems
