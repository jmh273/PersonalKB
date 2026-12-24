"""讀取文件來源(design D4):只讀、不碰資料庫。

🔴 這個模組只讀:MUST NOT 出現任何寫檔呼叫(掃描式守門 test_kb_write_gate 會抓)。
與資料庫的對照由呼叫端把既有文件整理成 `ExistingDoc` 傳進來;「沒有文字層、加密、損毀、編碼無法辨識」
不在這裡判定(要完整解析每個檔,讀取資料夾不該付這個成本),在匯入時逐檔回報。
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, NamedTuple

from app.services.documents.model import DocType
from app.services.library import source_scan
from app.services.library.roles import (
    PKB_SUFFIXES,
    ROLE_AUDIO,
    ROLE_POLISHED_TXT,
    ROLE_SUFFIX,
)
from app.services.library.source_scan import SourceError

SUPPORTED_EXTENSIONS: dict[str, DocType] = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md"}
UNSUPPORTED_HINT = "目前支援 PDF、.docx、.txt、.md"

REASON_IN_RECORDING_GROUP = "屬於錄音組,請用「匯入錄音」"
REASON_RAW_TRANSCRIPT = "這是未潤稿的逐字稿,不匯入"

DocStatus = Literal["new", "imported", "source_updated", "unavailable"]


class ExistingDoc(NamedTuple):
    """資料庫裡既有的文件(原檔大小與雜湊、所在分類與標題);`item_id` 供結果指回項目。"""

    source_key: str | None
    size: int
    sha256: str
    category_name: str
    title: str
    item_id: int | None = None


@dataclass
class DocFile:
    name: str
    path: Path
    doc_type: DocType
    status: DocStatus
    reason: str | None
    item_id: int | None
    source_key: str
    recorded_at: datetime
    recorded_at_source: Literal["manifest", "mtime"]


@dataclass
class DocScan:
    folder: Path
    preselect: list[str]
    files: list[DocFile]


def doc_source_key(folder: Path, filename: str) -> str:
    """文件的來源身分;加 `document:` 前綴,與錄音的 `資料夾/前綴` 在同一個 UNIQUE 欄位上永不相撞。"""
    return "document:" + source_scan.source_key(folder, filename)


def _extension(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def _is_candidate(name: str) -> bool:
    lowered = name.casefold()
    if lowered.startswith("~$") or lowered.endswith(PKB_SUFFIXES):
        return False
    return _extension(name) in SUPPORTED_EXTENSIONS


def _resolve_input(paths: list[str]) -> tuple[Path, list[str]]:
    """任一個指定的檔格式不支援就整個拒絕。"""
    selected = source_scan.normalize_inputs(paths)
    for name in selected.filenames:
        if _is_candidate(name):
            continue
        if name.startswith("~$"):
            raise SourceError("這是 Word 開檔時產生的暫存鎖定檔,不是文件")
        ext = _extension(name)
        raise SourceError(f"不支援 {ext or '這種檔案'};{UNSUPPORTED_HINT}")
    return selected.folder, selected.filenames


def _in_recording_group(name: str, lowered_names: set[str]) -> bool:
    """`<前綴>.polished.txt` 或 `<前綴>.txt`,且同資料夾有 `<前綴>.audio.mp3`。

    `X.polished.txt` 也可能其實是前綴 `X.polished` 的未潤稿 TXT(與錄音組的分組規則一致),兩種前綴都查。
    """
    stem = name[: -len(".txt")]
    prefixes = [stem]
    polished = ROLE_SUFFIX[ROLE_POLISHED_TXT][: -len(".txt")]  # ".polished"
    if stem.casefold().endswith(polished):
        prefixes.append(stem[: len(stem) - len(polished)])
    audio = ROLE_SUFFIX[ROLE_AUDIO]
    return any(prefix and (prefix + audio).casefold() in lowered_names for prefix in prefixes)


def recorded_at_of(folder: Path, path: Path, name: str) -> tuple[datetime, Literal["manifest", "mtime"]]:
    polished = ROLE_SUFFIX[ROLE_POLISHED_TXT]
    if name.casefold().endswith(polished):
        manifest = source_scan.read_manifest(folder, name[: -len(polished)])
        started = source_scan.manifest_started_at(manifest)
        if started is not None:
            return started, "manifest"
    return datetime.fromtimestamp(path.stat().st_mtime), "mtime"


def _unavailable_reason(name: str, lowered_names: set[str]) -> str | None:
    if _extension(name) != ".txt":
        return None
    if _in_recording_group(name, lowered_names):
        return REASON_IN_RECORDING_GROUP
    stem = name[: -len(".txt")]
    if (stem + ROLE_SUFFIX[ROLE_POLISHED_TXT]).casefold() in lowered_names:
        return REASON_RAW_TRANSCRIPT
    return None


def _classify(
    path: Path, key: str, existing: list[ExistingDoc]
) -> tuple[DocStatus, str | None, int | None]:
    """已匯入(來源身分相同)→ imported/source_updated;否則內容與別筆既有文件相同 → unavailable;否則 new。

    先比大小、大小相同才算 SHA-256;只對大小撞上的檔算雜湊。
    """
    size = path.stat().st_size
    for doc in existing:
        if doc.source_key == key:
            same = doc.size == size and source_scan.hash_file(path)[1] == doc.sha256
            return ("imported" if same else "source_updated"), None, doc.item_id
    digest: str | None = None
    for doc in existing:
        if doc.size != size:
            continue
        digest = digest or source_scan.hash_file(path)[1]
        if digest == doc.sha256:
            return "unavailable", f"內容與「{doc.category_name}/{doc.title}」相同", None
    return "new", None, None


def scan_documents(paths: list[str], kb_root: Path, existing: list[ExistingDoc]) -> DocScan:
    """指定的路徑(同一資料夾的檔案,或一個資料夾)→ 該資料夾第一層的支援檔案與各自的狀態。路徑不能用 → SourceError。"""
    folder, preselect_names = _resolve_input(paths)
    source_scan.check_not_knowledge_base(folder, kb_root)
    try:
        entries = sorted(
            (entry for entry in os.scandir(folder) if entry.is_file()), key=lambda e: e.name.casefold()
        )
    except OSError as exc:
        raise SourceError(f"無法讀取資料夾 {folder}:{exc}") from exc
    lowered_names = {entry.name.casefold() for entry in entries}
    files: list[DocFile] = []
    for entry in entries:
        if not _is_candidate(entry.name):
            continue
        path = Path(entry.path)
        key = doc_source_key(folder, entry.name)
        try:
            recorded_at, recorded_source = recorded_at_of(folder, path, entry.name)
        except OSError:
            continue  # 列出之後檔案不見了
        reason = _unavailable_reason(entry.name, lowered_names)
        status: DocStatus
        item_id: int | None = None
        try:
            if reason is not None:
                status = "unavailable"
                item_id = next((d.item_id for d in existing if d.source_key == key), None)
            else:
                status, reason, item_id = _classify(path, key, existing)
        except OSError as exc:
            status, reason = "unavailable", f"無法讀取檔案:{exc.strerror or exc}"
        files.append(
            DocFile(
                name=entry.name,
                path=path,
                doc_type=SUPPORTED_EXTENSIONS[_extension(entry.name)],
                status=status,
                reason=reason,
                item_id=item_id,
                source_key=key,
                recorded_at=recorded_at,
                recorded_at_source=recorded_source,
            )
        )
    listed = {f.name.casefold(): f.name for f in files}
    found = (listed.get(name.casefold()) for name in preselect_names)
    preselect = list(dict.fromkeys(name for name in found if name is not None))
    return DocScan(folder, preselect, files)
