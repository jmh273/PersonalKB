"""資料庫快照:server 模式在**資料庫升級之前**留一份(同時是每次更新前的備份)。

NAS 端更新腳本回退時,靠這份快照把資料庫還原成升級前的樣子:舊版程式讀不懂新版升級過的 schema,
只換回舊映像會讓舊版在已升級的資料庫上起不來(或更糟:起得來但行為不對)。
- 快照檔名 `<時間>-startup.db`,放在資料目錄的 db-snapshots/;名稱排序 = 時間順序。
- 🔴 更新腳本會在資料目錄放 `.update-marker`;它存在時**不修剪**快照,免得升級前那份被後來的快照擠掉
  (新版起不來時容器會在重啟迴圈裡每次啟動都再拍一份,後來那些已經是升級後的 schema)。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.version import runtime_path

SNAPSHOT_DIR_NAME = "db-snapshots"
UPDATE_MARKER_NAME = ".update-marker"
KEEP_STARTUP = 7


def snapshot_source_path(database_url: str) -> Path | None:
    """SQLite 資料庫檔的路徑;不是檔案型 SQLite 時回傳 None。"""
    url = make_url(database_url)
    if url.drivername not in {"sqlite", "sqlite+aiosqlite"} or not url.database or url.database == ":memory:":
        return None
    return Path(url.database)


def _backup(source: Path, dest: Path) -> None:
    # 用 sqlite3 的備份 API:它處理好 -wal / -shm,結果是單一檔案。
    with closing(sqlite3.connect(str(source))) as src, closing(sqlite3.connect(str(dest))) as dst:
        src.backup(dst)


def prune(snapshot_dir: Path, kind: str, keep: int) -> None:
    if runtime_path(UPDATE_MARKER_NAME).exists():
        return
    names = sorted(p for p in snapshot_dir.glob(f"*-{kind}.db") if p.is_file())
    for old in names[: max(0, len(names) - keep)]:
        old.unlink(missing_ok=True)


def snapshot_safely(db_path: Path, snapshot_dir: Path, kind: str, now: datetime) -> Path | None:
    """寫到暫存名再改正式名。失敗只印訊息、回傳 None,不中斷啟動。"""
    try:
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        final = snapshot_dir / f"{now:%Y%m%d-%H%M%S}-{kind}.db"
        tmp = final.with_name(final.name + ".tmp")
        tmp.unlink(missing_ok=True)
        _backup(db_path, tmp)
        tmp.replace(final)
        prune(snapshot_dir, kind, KEEP_STARTUP)
    except (OSError, sqlite3.Error) as exc:
        print(f"[snapshot] failed: {type(exc).__name__}: {exc}")
        return None
    return final
