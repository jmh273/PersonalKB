"""🔴 知識庫唯一的寫檔模組(design D5、D7、D8)。

- 其他模組 MUST NOT 對知識庫位置做任何寫入;掃描式守門 tests/unit/test_kb_write_gate.py 會抓。
- 每個寫入原語進場先 `_require_inside`:目的地解析成絕對路徑後必須在知識庫位置內,否則丟錯、不寫。
- 動到多個檔案的作業:`apply_renames` 先把作業寫成日誌(執行期資料目錄的 kb-journal/,不在知識庫資料夾),
  再依序改名;任一對失敗就反向改回、刪暫存、刪日誌。呼叫端在資料庫提交成功後 `mark_committed`,
  清掉 .pkb-bak/.pkb-del 後 `finish`;提交失敗則 `undo`。程式中途結束由 `recover` 在下次啟動處理。
"""

import hashlib
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.services.library.kb_location import is_inside, kb_root
from app.services.library.roles import PKB_BAK_SUFFIX, PKB_DEL_SUFFIX, PKB_TMP_SUFFIX
from app.version import runtime_path

JOURNAL_DIR_NAME = "kb-journal"
COPY_CHUNK = 1024 * 1024
RETRY_ATTEMPTS = 5
RETRY_DELAY_S = 0.2
SHARING_VIOLATION_CODES = frozenset({5, 32, 33})
MAX_LISTED_FILES = 5

PHASE_RENAMING = "renaming"
PHASE_COMMITTED = "committed"
CLEANUP_SUFFIXES = (PKB_BAK_SUFFIX, PKB_DEL_SUFFIX)

RenameFn = Callable[[Path, Path], None]
SleepFn = Callable[[float], None]


class KbFileError(Exception):
    """知識庫檔案作業失敗;訊息是給使用者看的原因(含檔名)。"""


class OutsideKnowledgeBaseError(KbFileError):
    """寫入目的地不在知識庫位置內。"""


class CategoryDirNotEmptyError(KbFileError):
    def __init__(self, names: list[str]) -> None:
        self.names = names
        super().__init__("分類資料夾裡還有其他檔案:" + "、".join(names))


@dataclass(frozen=True)
class CopyResult:
    size: int
    sha256: str


def journal_dir() -> Path:
    return runtime_path(JOURNAL_DIR_NAME)


def _os_rename(src: Path, dst: Path) -> None:
    os.rename(src, dst)


def _require_inside(path: Path) -> None:
    root = kb_root()
    if not is_inside(path, root):
        raise OutsideKnowledgeBaseError(f"拒絕寫入知識庫位置以外的路徑:{path}")


def _reason(exc: OSError) -> str:
    return exc.strerror or str(exc)


# --- 分類資料夾 ---


def create_category_dir(name: str) -> bool:
    """建立分類資料夾(含知識庫位置本身);已存在就沿用。回傳是否新建(讓呼叫端在資料庫失敗時能清掉)。"""
    target = kb_root() / name
    _require_inside(target)
    existed = target.is_dir()
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as exc:
        raise KbFileError(f"無法建立資料夾「{name}」:{_reason(exc)}") from exc
    return not existed


def rename_category_dir(
    old: str, new: str, *, rename_fn: RenameFn | None = None, sleep_fn: SleepFn | None = None
) -> None:
    """分類資料夾改名(單一 rename,原子;失敗即不變)。舊資料夾不存在就直接建新的。"""
    root = kb_root()
    source, target = root / old, root / new
    _require_inside(source)
    _require_inside(target)
    if not source.is_dir():
        os.makedirs(target, exist_ok=True)
        return
    if old.casefold() != new.casefold() and target.exists():
        raise KbFileError(f"已有名為「{new}」的資料夾或檔案,無法把「{old}」改成它")
    try:
        _rename_with_retry(source, target, rename_fn or _os_rename, sleep_fn or time.sleep)
    except OSError as exc:
        raise KbFileError(f"資料夾「{old}」無法改名(可能有檔案正在使用):{_reason(exc)}") from exc


def remove_category_dir(name: str) -> None:
    """刪除空的分類資料夾;非空 → CategoryDirNotEmptyError(列出最多 5 個檔名);不存在 → 不做事。"""
    target = kb_root() / name
    _require_inside(target)
    if not target.is_dir():
        return
    names = sorted(entry.name for entry in os.scandir(target))
    if names:
        raise CategoryDirNotEmptyError(names[:MAX_LISTED_FILES])
    try:
        os.rmdir(target)
    except OSError as exc:
        raise KbFileError(f"無法刪除資料夾「{name}」:{_reason(exc)}") from exc


# --- 單檔寫入與刪除 ---


def write_file_atomic(target: Path, data: bytes) -> None:
    """把位元組寫成單一檔案:同資料夾先寫 `<target>.pkb-tmp`(fsync),再 `os.replace` 換上去。

    `os.replace` 在同一磁碟區是原子的:取代時舊檔要嘛完整保留、要嘛完整換新。任一步失敗就刪暫存檔
    (刪不掉就留著,不掩蓋原錯誤),丟出 KbFileError。
    """
    _require_inside(target)
    scratch = target.with_name(target.name + PKB_TMP_SUFFIX)
    _require_inside(scratch)
    try:
        with scratch.open("wb") as writer:
            writer.write(data)
            writer.flush()
            os.fsync(writer.fileno())
        os.replace(scratch, target)
    except OSError as exc:
        try:
            os.remove(scratch)
        except OSError:
            pass
        raise KbFileError(f"無法寫入檔案「{target.name}」:{_reason(exc)}") from exc


def remove_file(target: Path, *, sleep_fn: SleepFn | None = None) -> None:
    """刪除單一檔案;不存在不算錯;被占用時重試(5 次、間隔 200 ms)後丟 KbFileError。"""
    _require_inside(target)
    do_sleep = sleep_fn or time.sleep
    for attempt in range(RETRY_ATTEMPTS):
        try:
            os.remove(target)
            return
        except FileNotFoundError:
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) in SHARING_VIOLATION_CODES and attempt < RETRY_ATTEMPTS - 1:
                do_sleep(RETRY_DELAY_S)
                continue
            raise KbFileError(f"無法刪除檔案「{target.name}」(可能正被其他程式使用):{_reason(exc)}") from exc
        except OSError as exc:
            raise KbFileError(f"無法刪除檔案「{target.name}」:{_reason(exc)}") from exc


# --- 複製 ---


def copy_to_temp(src: Path, dst_temp: Path) -> CopyResult:
    """把來源以 1 MiB 區塊複製到暫存檔,邊寫邊算 SHA-256,fsync,再套用來源修改時間。

    雜湊的是「複製時讀到的位元組」。來源只以唯讀開啟、不改它的任何屬性。
    """
    _require_inside(dst_temp)
    os.makedirs(dst_temp.parent, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with src.open("rb") as reader, dst_temp.open("wb") as writer:
        while chunk := reader.read(COPY_CHUNK):
            writer.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    stat = src.stat()
    os.utime(dst_temp, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    return CopyResult(size=size, sha256=digest.hexdigest())


def discard_temps(paths: Sequence[Path]) -> None:
    """刪除暫存檔(不存在就略過);只能刪知識庫內的。"""
    for path in paths:
        _require_inside(path)
        try:
            os.remove(path)
        except FileNotFoundError:
            continue
        except OSError:
            continue  # 刪不掉的暫存檔留給下次啟動的回復與人工處理,不掩蓋原本的錯誤


# --- 批次改名與日誌 ---


def _journal_path(op_id: str) -> Path:
    return journal_dir() / f"{op_id}.json"


def _write_journal(op_id: str, phase: str, pairs: Sequence[tuple[Path, Path]], temps: Sequence[Path]) -> None:
    directory = journal_dir()
    os.makedirs(directory, exist_ok=True)
    body = {
        "op_id": op_id,
        "phase": phase,
        "pairs": [[str(src), str(dst)] for src, dst in pairs],
        "temps": [str(path) for path in temps],
    }
    target = _journal_path(op_id)
    scratch = target.with_suffix(".json.tmp")
    with scratch.open("w", encoding="utf-8") as handle:
        json.dump(body, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(scratch, target)


def _read_journal(op_id: str) -> tuple[str, list[tuple[Path, Path]], list[Path]]:
    data = json.loads(_journal_path(op_id).read_text(encoding="utf-8"))
    pairs = [(Path(src), Path(dst)) for src, dst in data["pairs"]]
    return str(data["phase"]), pairs, [Path(p) for p in data["temps"]]


def _delete_journal(op_id: str) -> None:
    try:
        os.remove(_journal_path(op_id))
    except FileNotFoundError:
        pass


def _rename_with_retry(src: Path, dst: Path, rename_fn: RenameFn, sleep_fn: SleepFn) -> None:
    """Windows 共用違規(別的程式正開著檔案)最多重試 5 次、間隔 200 ms;其他錯誤直接丟出。"""
    for attempt in range(RETRY_ATTEMPTS):
        try:
            rename_fn(src, dst)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in SHARING_VIOLATION_CODES or attempt == RETRY_ATTEMPTS - 1:
                raise
            sleep_fn(RETRY_DELAY_S)


def _rollback(
    pairs: Sequence[tuple[Path, Path]], rename_fn: RenameFn, sleep_fn: SleepFn
) -> list[str]:
    """反向改回:新名稱在、舊名稱不在的那些對。回傳改不回去的檔名。"""
    failed: list[str] = []
    for src, dst in reversed(pairs):
        if dst.exists() and not src.exists():
            try:
                _rename_with_retry(dst, src, rename_fn, sleep_fn)
            except OSError:
                failed.append(dst.name)
    return failed


def apply_renames(
    op_id: str,
    pairs: Sequence[tuple[Path, Path]],
    temps: Sequence[Path] = (),
    *,
    rename_fn: RenameFn | None = None,
    sleep_fn: SleepFn | None = None,
) -> None:
    """依序改名;全部成功才算成功。失敗 → 已完成的反向改回、刪 temps、刪日誌,丟出含檔名的 KbFileError。

    目的檔已存在一律拒絕(只差大小寫的同一個檔除外),且在任何改名之前就檢查。
    """
    do_rename = rename_fn or _os_rename
    do_sleep = sleep_fn or time.sleep
    vacated: set[str] = set()  # 前面的對會讓出來的路徑(例如更新:正式檔先改成 .pkb-bak,暫存檔再改成正式檔)
    for src, dst in pairs:
        _require_inside(src)
        _require_inside(dst)
        same_file = str(src).casefold() == str(dst).casefold()
        if dst.exists() and not same_file and str(dst).casefold() not in vacated:
            raise KbFileError(f"已有同名檔案,不覆寫:{dst.name}")
        vacated.add(str(src).casefold())
    _write_journal(op_id, PHASE_RENAMING, pairs, temps)
    for src, dst in pairs:
        try:
            _rename_with_retry(src, dst, do_rename, do_sleep)
        except OSError as exc:
            stuck = _rollback(pairs, do_rename, do_sleep)
            discard_temps(temps)
            message = f"檔案「{src.name}」無法移動或改名(可能正被其他程式使用):{_reason(exc)}"
            if stuck:
                # 日誌保留,下次啟動 recover 再試一次。
                message += ";以下檔案也沒能改回原名:" + "、".join(stuck)
            else:
                _delete_journal(op_id)
            raise KbFileError(message) from exc


def mark_committed(op_id: str) -> None:
    """資料庫提交成功後呼叫:之後的啟動回復只往前清理,不再往回滾。"""
    _, pairs, temps = _read_journal(op_id)
    _write_journal(op_id, PHASE_COMMITTED, pairs, temps)


def _cleanup_files(pairs: Sequence[tuple[Path, Path]]) -> list[str]:
    failed: list[str] = []
    for _src, dst in pairs:
        if dst.name.endswith(CLEANUP_SUFFIXES):
            _require_inside(dst)
            try:
                os.remove(dst)
            except FileNotFoundError:
                continue
            except OSError:
                failed.append(dst.name)
    return failed


def finish(op_id: str) -> list[str]:
    """清掉 .pkb-bak/.pkb-del 並刪日誌。回傳刪不掉的檔名(有的話日誌保留,下次啟動再清)。"""
    _, pairs, _temps = _read_journal(op_id)
    failed = _cleanup_files(pairs)
    if not failed:
        _delete_journal(op_id)
    return failed


def undo(op_id: str, *, rename_fn: RenameFn | None = None, sleep_fn: SleepFn | None = None) -> list[str]:
    """資料庫提交失敗時呼叫:反向改回、刪暫存、刪日誌。回傳改不回去的檔名。"""
    _, pairs, temps = _read_journal(op_id)
    stuck = _rollback(pairs, rename_fn or _os_rename, sleep_fn or time.sleep)
    discard_temps(temps)
    if not stuck:
        _delete_journal(op_id)
    return stuck


def recover(*, rename_fn: RenameFn | None = None, sleep_fn: SleepFn | None = None) -> list[str]:
    """啟動回復:renaming 的日誌往回滾,committed 的日誌往前清。回傳無法處理的日誌說明(空 = 全部完成)。"""
    directory = journal_dir()
    if not directory.is_dir():
        return []
    problems: list[str] = []
    for entry in sorted(directory.glob("*.json")):
        op_id = entry.stem
        try:
            phase, _pairs, _temps = _read_journal(op_id)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"無法讀取作業日誌 {entry.name},已保留:{exc}")
            continue
        try:
            if phase == PHASE_COMMITTED:
                failed = finish(op_id)
            else:
                failed = undo(op_id, rename_fn=rename_fn, sleep_fn=sleep_fn)
        except (OSError, KbFileError) as exc:
            problems.append(f"作業日誌 {entry.name} 處理失敗,已保留:{exc}")
            continue
        if failed:
            problems.append(f"作業日誌 {entry.name} 有檔案無法處理,已保留:" + "、".join(failed))
    return problems
