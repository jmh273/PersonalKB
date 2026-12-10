"""0002_library 的 migration 在獨立的 SQLite 檔上走一遍(同步測試:alembic 的 env 自己開事件迴圈)。"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command
from app.config import settings
from app.db_migrations import alembic_config


@pytest.fixture
def db_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "migration.db"
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + path.as_posix())
    yield path


def _config() -> Config:
    return alembic_config()


def _sql(path: Path, statement: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(statement).fetchall()


def _table_sql(path: Path, table: str) -> str:
    rows = _sql(path, f"SELECT sql FROM sqlite_master WHERE type='table' AND name='{table}'")
    assert len(rows) == 1, f"table {table} missing"
    return str(rows[0][0])


def test_upgrade_creates_the_three_tables_with_their_constraints(db_file: Path) -> None:
    command.upgrade(_config(), "head")
    tables = {str(r[0]) for r in _sql(db_file, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"categories", "items", "item_files"} <= tables
    assert "UNIQUE (name_key)" in _table_sql(db_file, "categories")
    items_sql = _table_sql(db_file, "items")
    assert "UNIQUE (category_id, title_key)" in items_sql
    assert "UNIQUE (source_key)" in items_sql
    assert "CHECK (kind IN ('recording', 'document'))" in items_sql
    assert "name" not in [str(r[1]) for r in _sql(db_file, "PRAGMA table_info(items)")]


def test_kind_other_is_rejected_by_the_check(db_file: Path) -> None:
    command.upgrade(_config(), "head")
    with closing(sqlite3.connect(db_file)) as conn:
        conn.execute("INSERT INTO categories (name, name_key) VALUES ('a', 'a')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO items (kind, category_id, title, title_key) VALUES ('other', 1, 't', 't')"
            )
        conn.execute(
            "INSERT INTO items (kind, category_id, title, title_key) VALUES ('recording', 1, 't', 't')"
        )


def test_downgrade_restores_the_example_items_table_and_upgrade_works_again(db_file: Path) -> None:
    command.upgrade(_config(), "head")
    command.downgrade(_config(), "0001")
    columns = [str(r[1]) for r in _sql(db_file, "PRAGMA table_info(items)")]
    assert columns == ["id", "name", "created_at"]
    tables = {str(r[0]) for r in _sql(db_file, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "categories" not in tables and "item_files" not in tables
    command.upgrade(_config(), "head")
    assert "category_id" in [str(r[1]) for r in _sql(db_file, "PRAGMA table_info(items)")]
