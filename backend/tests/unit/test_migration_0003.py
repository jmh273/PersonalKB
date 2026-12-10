"""0003_index_and_settings 在獨立的 SQLite 檔上走一遍(同步測試:alembic 的 env 自己開事件迴圈)。"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from alembic import command
from app.config import settings
from app.db_migrations import alembic_config

NEW_TABLES = {"segments", "item_index", "app_settings", "llm_usage"}
OLD_TABLES = {"categories", "items", "item_files"}


@pytest.fixture
def db_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "migration.db"
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + path.as_posix())
    yield path


def _tables(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as conn:
        return {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _seed_item(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO categories (name, name_key) VALUES ('a', 'a')")
    conn.execute(
        "INSERT INTO items (kind, category_id, title, title_key) VALUES ('recording', 1, 't', 't')"
    )


def _segment(conn: sqlite3.Connection, seq: int, start: str, end: str) -> None:
    conn.execute(
        "INSERT INTO segments (item_id, seq, text, text_sha256, start_ms, end_ms) "
        f"VALUES (1, {seq}, 'x', 'h', {start}, {end})"
    )


def test_upgrade_creates_the_four_tables(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    assert NEW_TABLES <= _tables(db_file)


def test_segment_time_must_be_a_pair(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        with pytest.raises(sqlite3.IntegrityError):
            _segment(conn, 0, "1", "NULL")
        with pytest.raises(sqlite3.IntegrityError):
            _segment(conn, 0, "NULL", "1")
        _segment(conn, 0, "NULL", "NULL")  # 兩個都空(沒有時間對應)是合法的
        _segment(conn, 1, "1", "2")


def test_segment_item_and_seq_are_unique(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _segment(conn, 0, "NULL", "NULL")
        with pytest.raises(sqlite3.IntegrityError):
            _segment(conn, 0, "NULL", "NULL")


def test_deleting_an_item_removes_its_segments_and_index_row(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _segment(conn, 0, "NULL", "NULL")
        conn.execute("INSERT INTO item_index (item_id, segmenter, source_sha256) VALUES (1, 'recording/1', 'h')")
        conn.execute("DELETE FROM items WHERE id = 1")
        assert conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM item_index").fetchone()[0] == 0


def test_unknown_cost_is_stored_as_null(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        conn.execute(
            "INSERT INTO llm_usage (purpose, model, input_tokens, output_tokens, thinking_tokens, ok, estimated) "
            "VALUES ('answer', 'm', 1, 2, 3, 1, 0)"
        )
        assert conn.execute("SELECT cost_usd FROM llm_usage").fetchone()[0] is None


def test_downgrade_drops_only_the_new_tables_and_upgrade_works_again(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    command.downgrade(alembic_config(), "0002")
    tables = _tables(db_file)
    assert not NEW_TABLES & tables
    assert OLD_TABLES <= tables
    command.upgrade(alembic_config(), "head")
    assert NEW_TABLES <= _tables(db_file)
