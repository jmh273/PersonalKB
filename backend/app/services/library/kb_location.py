"""知識庫位置。每次呼叫都讀設定,測試與執行期改設定值立即生效。

優先序(design D12):設定頁的覆寫值(行程內,`__main__.serve()` 啟動時從資料庫載入、
`PUT /settings/kb-dir` 成功後更新)> `PKB_KB_DIR` 環境設定 > 執行期資料目錄下的 KnowledgeBase。
"""

import os
from pathlib import Path
from typing import Literal

from app.config import settings
from app.version import runtime_path

DEFAULT_KB_DIR_NAME = "KnowledgeBase"


KbSource = Literal["default", "env", "ui"]

_override: str | None = None


class KbLocationError(Exception):
    """知識庫位置的設定值無效;訊息是給使用者看的原因。"""


def set_override(path: str | None) -> None:
    """設定頁的覆寫值(完整路徑);None 清除。呼叫端負責先驗證是完整路徑。"""
    global _override
    _override = path.strip() if path and path.strip() else None


def get_override() -> str | None:
    return _override


def kb_source() -> KbSource:
    if _override is not None:
        return "ui"
    return "env" if settings.KB_DIR.strip() else "default"


def kb_root() -> Path:
    """知識庫位置:設定頁覆寫值 > 環境設定;都沒有 → 執行期資料目錄下的 KnowledgeBase;非絕對路徑 → 拒絕。

    🔴 不回落預設:回落會讓資料靜默寫到使用者沒預期的地方。
    """
    if _override is not None:
        path = Path(_override)
        if not path.is_absolute():
            raise KbLocationError(f"知識庫位置必須是完整路徑,目前設定為「{_override}」(設定頁)")
        return path
    raw = settings.KB_DIR.strip()
    if not raw:
        return runtime_path(DEFAULT_KB_DIR_NAME)
    path = Path(raw)
    if not path.is_absolute():
        raise KbLocationError(f"知識庫位置必須是完整路徑,目前設定為「{raw}」(PKB_KB_DIR)")
    return path


def _key_parts(path: str | Path) -> tuple[str, ...]:
    resolved = Path(os.path.realpath(os.fspath(path)))
    return tuple(part.casefold() for part in resolved.parts)


def is_inside(path: str | Path, root: str | Path) -> bool:
    """path 是否在 root 之內(含 root 本身);解析成絕對路徑後以 casefold 逐段比對。"""
    inner = _key_parts(path)
    outer = _key_parts(root)
    return inner[: len(outer)] == outer
