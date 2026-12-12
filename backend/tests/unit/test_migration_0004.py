"""0004_conversations 在獨立的 SQLite 檔上走一遍(同步測試:alembic 的 env 自己開事件迴圈)。"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from alembic import command
from app.config import settings
from app.db_migrations import alembic_config

NEW_TABLES = {"conversations", "conversation_turns", "turn_sources"}
NOW = "2000-01-01 00:00:00"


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


def _seed_conversation(conn: sqlite3.Connection, *, with_source: bool = True) -> None:
    conn.execute(
        f"INSERT INTO conversations (title, created_at, updated_at) VALUES ('c', '{NOW}', '{NOW}')"
    )
    _turn(conn, 1)
    if with_source:
        conn.execute(
            "INSERT INTO turn_sources (turn_id, position, code, item_id, title, category_name, kind,"
            " timed, excerpt) VALUES (1, 1, 1, 1, 't', 'a', 'recording', 0, 'x')"
        )


def _turn(conn: sqlite3.Connection, seq: int) -> None:
    conn.execute(
        "INSERT INTO conversation_turns (conversation_id, seq, question, rewrite_fallback, status,"
        f" excluded_items, created_at) VALUES (1, {seq}, 'q', 0, 'answered', 0, '{NOW}')"
    )


def _count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_upgrade_from_0003_adds_three_tables_and_keeps_old_rows(db_file: Path) -> None:
    command.upgrade(alembic_config(), "0003")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        conn.commit()
    assert not NEW_TABLES & _tables(db_file)
    command.upgrade(alembic_config(), "head")
    assert NEW_TABLES <= _tables(db_file)
    with closing(_connect(db_file)) as conn:
        assert _count(conn, "categories") == 1 and _count(conn, "items") == 1


def test_deleting_an_item_nulls_the_source_item_id_but_keeps_the_row(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _seed_conversation(conn)
        conn.execute("DELETE FROM items WHERE id = 1")
        assert _count(conn, "turn_sources") == 1
        assert conn.execute("SELECT item_id FROM turn_sources").fetchone()[0] is None


def test_deleting_a_conversation_removes_its_turns_and_sources(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _seed_conversation(conn)
        conn.execute("DELETE FROM conversations WHERE id = 1")
        assert _count(conn, "conversation_turns") == 0
        assert _count(conn, "turn_sources") == 0


def test_same_seq_in_one_conversation_is_rejected(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_conversation(conn, with_source=False)
        with pytest.raises(sqlite3.IntegrityError):
            _turn(conn, 1)
        _turn(conn, 2)


def test_downgrade_to_0003_drops_the_three_tables(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    command.downgrade(alembic_config(), "0003")
    assert not NEW_TABLES & _tables(db_file)
    assert "llm_usage" in _tables(db_file)
