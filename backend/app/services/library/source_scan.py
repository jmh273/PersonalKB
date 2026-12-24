"""讀取來源資料夾(VoiceTranscribe 的主題資料夾):分組、可否匯入、日期、長度、與已匯入內容比對。

🔴 這個模組只讀:MUST NOT 出現任何寫檔呼叫(掃描式守門 test_kb_write_gate 會抓)。
不碰資料庫;與資料庫的對照(已匯入／來源已更新)由 imports 服務呼叫 compare() 完成。
"""

import hashlib
import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.services.library import transcripts
from app.services.library.kb_location import is_inside
from app.services.library.roles import (
    EXTENSION_MARKER_SUFFIXES,
    MANIFEST_SUFFIX,
    PART_SUFFIX,
    ROLE_AUDIO,
    ROLE_POLISHED_SRT,
    ROLE_POLISHED_TXT,
    ROLE_SUFFIX,
    TMP_SUFFIX,
    split_role,
)

REASON_NO_MP3 = "沒有 MP3"
REASON_NO_TXT = "沒有潤稿 TXT"
REASON_PROCESSING = "VoiceTranscribe 還在處理"
REASON_ENCODING = "潤稿 TXT 的文字編碼無法辨識"

HASH_CHUNK = 1024 * 1024


class SourceError(Exception):
    """來源路徑不能用;訊息是給使用者看的原因。"""


@dataclass
class GroupInfo:
    prefix: str
    files: dict[str, Path] = field(default_factory=dict)  # 角色 → 來源檔
    reason: str | None = None  # 不為 None = 不可匯入
    recorded_at: datetime | None = None
    recorded_at_source: str | None = None  # 'manifest' | 'mtime'
    duration_s: float | None = None
    timed: bool = False

    @property
    def has_srt(self) -> bool:
        return ROLE_POLISHED_SRT in self.files

    @property
    def has_polished_txt(self) -> bool:
        return ROLE_POLISHED_TXT in self.files


@dataclass
class NormalizedInput:
    folder: Path
    filenames: list[str]  # 指定的是檔案時,各檔檔名(用來預選);資料夾則為空


def clean_path(raw: str) -> str:
    """去頭尾空白與成對雙引號。讀取端點與選擇視窗的起始位置共用。"""
    text = raw.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].strip()
    return text


def normalize_inputs(paths: list[str]) -> NormalizedInput:
    """一個資料夾,或同一個資料夾裡的一個以上檔案(import-source-picker D5)。"""
    texts = [clean_path(raw) for raw in paths]
    if not texts or not all(texts):
        raise SourceError("請填入來源資料夾或檔案的路徑")
    found = [Path(text) for text in texts]
    folders = 0
    for text, path in zip(texts, found, strict=True):
        if path.is_dir():
            folders += 1
        elif not path.is_file():
            raise SourceError(f"找不到路徑:{text}")
    if folders:
        if len(found) > 1:
            raise SourceError("一次只能選一個資料夾")
        return NormalizedInput(found[0], [])
    parents = {os.path.realpath(path.parent).casefold() for path in found}
    if len(parents) > 1:
        raise SourceError("一次只能選同一個資料夾裡的檔案")
    return NormalizedInput(found[0].parent, [path.name for path in found])


def source_key(folder: Path, prefix: str) -> str:
    """來源身分:資料夾(解析後絕對路徑)與前綴,不分大小寫。"""
    resolved = os.path.realpath(os.fspath(folder))
    return resolved.casefold() + "/" + prefix.casefold()


def check_not_knowledge_base(folder: Path, kb_root: Path) -> None:
    if is_inside(folder, kb_root):
        raise SourceError("不能從知識庫本身匯入")
    if is_inside(kb_root, folder):
        raise SourceError("來源資料夾包含知識庫位置,不能從它匯入")


def _names_in(folder: Path) -> list[str]:
    try:
        return sorted(entry.name for entry in os.scandir(folder) if entry.is_file())
    except OSError as exc:
        raise SourceError(f"無法讀取資料夾 {folder}:{exc}") from exc


def _collect(folder: Path) -> dict[str, GroupInfo]:
    names = _names_in(folder)
    lowered = {name.casefold() for name in names}
    groups: dict[str, GroupInfo] = {}

    def group_for(prefix: str) -> GroupInfo:
        return groups.setdefault(prefix.casefold(), GroupInfo(prefix=prefix))

    processing: set[str] = set()
    for name in names:
        lowered_name = name.casefold()
        if lowered_name.endswith(PART_SUFFIX) and len(name) > len(PART_SUFFIX):
            processing.add(name[: len(name) - len(PART_SUFFIX)].casefold())
            group_for(name[: len(name) - len(PART_SUFFIX)])
            continue
        for suffix in ROLE_SUFFIX.values():
            tmp_suffix = suffix + TMP_SUFFIX
            if lowered_name.endswith(tmp_suffix) and len(name) > len(tmp_suffix):
                processing.add(name[: len(name) - len(tmp_suffix)].casefold())
                group_for(name[: len(name) - len(tmp_suffix)])
        found = split_role(name)
        if found is None:
            continue
        prefix, role = found
        if role != ROLE_AUDIO and _is_extended_prefix(prefix, lowered):
            continue
        group_for(prefix).files[role] = folder / name
    for key in processing:
        groups[key].reason = REASON_PROCESSING
    return dict(sorted(groups.items()))


def _is_extended_prefix(prefix: str, lowered_names: set[str]) -> bool:
    """`X.polished.txt` / `X.polished.srt`:前綴 X 以 `.polished` 結尾?不是這個形狀就不用查。

    角色後綴是 `.polished.txt`,所以檔名 `A.polished.txt` 的前綴是 `A`;它是否其實是
    前綴 `A.polished` 的未潤稿 `<前綴>.txt`,看 `A.polished` 有沒有自己的 MP3 或身分檔。
    """
    extended = prefix.casefold() + ".polished"
    return any((extended + marker) in lowered_names for marker in EXTENSION_MARKER_SUFFIXES)


def read_manifest(folder: Path, prefix: str) -> dict[str, object] | None:
    manifest_name = (prefix + MANIFEST_SUFFIX).casefold()
    for entry in os.scandir(folder):
        if entry.name.casefold() == manifest_name and entry.is_file():
            try:
                data = json.loads(Path(entry.path).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return None
            return data if isinstance(data, dict) else None
    return None


def manifest_started_at(manifest: dict[str, object] | None) -> datetime | None:
    if manifest is None:
        return None
    raw = manifest.get("started_at")
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _manifest_duration(manifest: dict[str, object] | None) -> float | None:
    if manifest is None:
        return None
    raw = manifest.get("total_duration_s")
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _fill_details(folder: Path, group: GroupInfo) -> None:
    manifest = read_manifest(folder, group.prefix)
    started = manifest_started_at(manifest)
    if started is not None:
        group.recorded_at, group.recorded_at_source = started, "manifest"
    else:
        mtime = group.files[ROLE_AUDIO].stat().st_mtime
        group.recorded_at, group.recorded_at_source = datetime.fromtimestamp(mtime), "mtime"

    cues: list[transcripts.Cue] | None = None
    srt_path = group.files.get(ROLE_POLISHED_SRT)
    if srt_path is not None:
        try:
            cues = transcripts.parse_srt(transcripts.decode_text(srt_path.read_bytes()))
        except (transcripts.TranscriptError, OSError):
            cues = None

    duration = _manifest_duration(manifest)
    if duration is None and cues:
        duration = cues[-1].end_ms / 1000
    group.duration_s = duration

    lines = transcripts.parse_txt(transcripts.decode_text(group.files[ROLE_POLISHED_TXT].read_bytes()))
    group.timed = transcripts.align(lines, cues)


def scan_folder(folder: Path, kb_root: Path) -> list[GroupInfo]:
    """列出來源資料夾第一層的錄音組(含不可匯入的,附原因)。來源在知識庫內或包含知識庫 → SourceError。"""
    check_not_knowledge_base(folder, kb_root)
    groups = list(_collect(folder).values())
    for group in groups:
        if group.reason is not None:
            continue
        if ROLE_AUDIO not in group.files:
            group.reason = REASON_NO_MP3
        elif ROLE_POLISHED_TXT not in group.files:
            group.reason = REASON_NO_TXT
        else:
            try:
                _fill_details(folder, group)
            except transcripts.TranscriptError:
                group.reason = REASON_ENCODING
            except OSError as exc:
                group.reason = f"無法讀取檔案:{exc}"
    return groups


def find_preselect(groups: list[GroupInfo], filenames: list[str]) -> list[str]:
    """指定的檔各自所屬那一組的前綴,依指定順序、同組只留一個;不屬於任何組的略過。"""
    owner = {path.name.casefold(): group.prefix for group in groups for path in group.files.values()}
    found = (owner.get(name.casefold()) for name in filenames)
    return list(dict.fromkeys(prefix for prefix in found if prefix is not None))


def hash_file(path: Path) -> tuple[int, str]:
    """(大小, SHA-256);唯讀串流。"""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def compare_files(stored: Mapping[str, tuple[int, str]], files: Mapping[str, Path]) -> bool:
    """已存的(角色 → (大小, 雜湊))與現在的來源檔是否相同:組成 → 大小 → 雜湊(大小不同就不算雜湊)。"""
    if set(stored) != set(files):
        return False
    for role, (size, _digest) in stored.items():
        try:
            if files[role].stat().st_size != size:
                return False
        except OSError:
            return False
    for role, (_size, digest) in stored.items():
        try:
            if hash_file(files[role])[1] != digest:
                return False
        except OSError:
            return False
    return True


def compare(stored: Mapping[str, tuple[int, str]], folder: Path, prefix: str) -> bool:
    """同 compare_files,但由資料夾與前綴找出現在的來源檔;組已不存在 → 不同。"""
    group = _collect(folder).get(prefix.casefold())
    if group is None:
        return False
    return compare_files(stored, group.files)
