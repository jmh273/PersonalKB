import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.db_snapshots import KEEP_STARTUP, UPDATE_MARKER_NAME, snapshot_safely
from app.version import DATA_DIR_ENV


@pytest.fixture
def db_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    path = tmp_path / "live.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE t (v INTEGER)")
        conn.execute("INSERT INTO t VALUES (1)")
    return path


def test_snapshot_is_a_readable_copy(db_file: Path, tmp_path: Path) -> None:
    out = snapshot_safely(db_file, tmp_path / "snaps", "startup", datetime(2000, 1, 1, 0, 0, 0))
    assert out is not None and out.name.endswith("-startup.db")
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT v FROM t").fetchall() == [(1,)]


def test_old_snapshots_are_pruned(db_file: Path, tmp_path: Path) -> None:
    snaps = tmp_path / "snaps"
    start = datetime(2000, 1, 1)
    for i in range(KEEP_STARTUP + 3):
        snapshot_safely(db_file, snaps, "startup", start + timedelta(seconds=i))
    assert len(list(snaps.glob("*-startup.db"))) == KEEP_STARTUP


def test_update_marker_stops_pruning(db_file: Path, tmp_path: Path) -> None:
    # 更新進行中不修剪:升級前那份最早的快照不能被後來的擠掉。
    (tmp_path / UPDATE_MARKER_NAME).write_text("")
    snaps = tmp_path / "snaps"
    start = datetime(2000, 1, 1)
    for i in range(KEEP_STARTUP + 3):
        snapshot_safely(db_file, snaps, "startup", start + timedelta(seconds=i))
    assert len(list(snaps.glob("*-startup.db"))) == KEEP_STARTUP + 3
