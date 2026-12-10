"""文件標題與檔名(純函式,design D3):原檔名 → 標題基底與小寫副檔名;撞名取第一個不衝突的標題。"""

import os
from collections.abc import Iterable

from app.services.library.names import (
    FORBIDDEN_CHARS,
    RESERVED_DEVICE_NAMES,
    name_key,
    unique_title,
)
from app.services.library.roles import PKB_SUFFIXES

MAX_TITLE_CHARS = 100  # 與分類名上限一致;起點,未量測
MAX_PATH_CHARS = 259  # Windows 260 字元上限(含結尾字元)減一;不假設 LongPathsEnabled
UNTITLED = "未命名"


def _clean(stem: str) -> str:
    cleaned = "".join("_" if ch in FORBIDDEN_CHARS or ord(ch) < 32 or ord(ch) == 127 else ch for ch in stem)
    cleaned = cleaned.strip().rstrip(". ")  # Windows 會默默去掉結尾句點,檔名就對不上標題
    if len(cleaned) > MAX_TITLE_CHARS:
        cleaned = cleaned[:MAX_TITLE_CHARS].rstrip(". ")
    if not cleaned:
        return UNTITLED
    if cleaned.split(".")[0].rstrip().upper() in RESERVED_DEVICE_NAMES:
        return "_" + cleaned
    return cleaned


def split_doc_name(filename: str) -> tuple[str, str, bool]:
    """原檔名 → (標題基底, 小寫副檔名, 是否因清理而與原主檔名不同)。以 `.` 開頭的標題允許(`.notes.md` → `.notes`)。"""
    stem, ext = os.path.splitext(filename)
    title = _clean(stem)
    return title, ext.lower(), title != stem


def _folder_taken_keys(ext: str, folder_names: Iterable[str]) -> set[str]:
    keys: set[str] = set()
    for name in folder_names:
        for suffix in PKB_SUFFIXES:
            if name.casefold().endswith(suffix):
                name = name[: len(name) - len(suffix)]
                break
        if name.casefold().endswith(ext.casefold()) and len(name) > len(ext):
            keys.add(name_key(name[: len(name) - len(ext)]))
    return keys


def pick_doc_title(
    base: str, ext: str, taken_title_keys: Iterable[str], folder_names: Iterable[str]
) -> str:
    """第一個不衝突的標題。占用 = 資料庫標題(含資料夾內錄音角色檔占用的標題,由呼叫端併入 `taken_title_keys`)
    ∪ 資料夾內副檔名同為 `ext` 的檔(含暫存)去掉副檔名後的名稱;不同副檔名的檔不算占用。"""
    taken = set(taken_title_keys) | _folder_taken_keys(ext, folder_names)
    return unique_title(base, taken)
