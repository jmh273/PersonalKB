"""0006_page_links(page-links D2)在獨立的 SQLite 檔上走一遍。"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from alembic import command
from app.config import settings
from app.db_migrations import alembic_config

NEW_TABLES = {"recording_docs", "recording_doc_ranges", "page_marks", "recording_parses"}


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


def _seed(conn: sqlite3.Connection) -> None:
    """1 = 錄音、2 = PDF(手動位移 −3)。"""
    conn.execute("INSERT INTO categories (name, name_key) VALUES ('a', 'a')")
    for kind, title in (("recording", "r"), ("document", "d")):
        conn.execute("INSERT INTO items (kind, category_id, title, title_key) VALUES (?, 1, ?, ?)", (kind, title, title))
    conn.execute(
        "INSERT INTO pdf_documents (item_id, file_sha256, page_count, plan_rule, page_offset, page_offset_manual)"
        " VALUES (2, 'f', 9, 'pdf/3', -3, 1)"
    )


def _mark(conn: sqlite3.Connection, **values: object) -> None:
    row = {
        "recording_id": 1, "origin": "auto", "state": "active", "start_ms": 0, "cue_text": "句", "seq": 0,
        "spoken_page": 3, "cue_repeats": 1, **values,
    }  # fmt: skip
    columns = ", ".join(row)
    conn.execute(f"INSERT INTO page_marks ({columns}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


def _fill(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO recording_docs (recording_id, document_id, sort_order) VALUES (1, 2, 0)")
    conn.execute(
        "INSERT INTO recording_doc_ranges (recording_id, document_id, from_ms, cue_text, cue_repeats)"
        " VALUES (1, 2, 5, '句', 1)"
    )
    conn.execute("INSERT INTO recording_parses (recording_id, srt_sha256, rule) VALUES (1, 's', 'pages/1')")
    _mark(conn)
    _mark(conn, origin="manual", spoken_page=None, document_id=2, pdf_page=4, check_reason="doc_changed")


def test_upgrade_from_0005_keeps_old_rows_and_the_offset(db_file: Path) -> None:
    command.upgrade(alembic_config(), "0005")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        conn.commit()
    assert not NEW_TABLES & _tables(db_file)
    command.upgrade(alembic_config(), "head")
    assert NEW_TABLES <= _tables(db_file)
    with closing(_connect(db_file)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone() == (2,)
        assert conn.execute(
            "SELECT page_offset, page_offset_manual, page_offset_check FROM pdf_documents"
        ).fetchone() == (-3, 1, 0)


@pytest.mark.parametrize(
    "values",
    [
        {"origin": "guess"},
        {"state": "gone"},
        {"check_reason": "odd"},
        {"pdf_page": 4},
        {"origin": "manual", "spoken_page": None},
        {"spoken_page": None},
        {"moved_pdf_page": 4},
        {"moved_document_id": 2},
        {"cue_repeats": 0},
        {"cue_repeats": None},
    ],
    ids=["來源", "狀態", "原因", "指定頁沒有文件", "手動沒有頁", "自動沒有講出的頁", "記下的頁沒有文件", "文件沒有記下的頁", "出現次數為零", "出現次數為空"],
)
def test_check_constraints(db_file: Path, values: dict[str, object]) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        _fill(conn)
        with pytest.raises(sqlite3.IntegrityError):
            _mark(conn, **values)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO recording_docs (recording_id, document_id, sort_order) VALUES (1, 2, 1)",
        "INSERT INTO recording_doc_ranges (recording_id, document_id, from_ms, cue_text) VALUES (1, 2, 5, 'x')",
    ],
    ids=["同一份連兩次", "同一時間兩個分界"],
)
def test_unique_constraints(db_file: Path, statement: str) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        _fill(conn)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(statement)


def test_deleting_the_recording_removes_everything_about_it(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        _fill(conn)
        conn.execute("DELETE FROM items WHERE id = 1")
        assert [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sorted(NEW_TABLES)] == [0, 0, 0, 0]
        assert conn.execute("SELECT page_offset FROM pdf_documents").fetchone() == (-3,)


def test_the_remembered_document_is_a_foreign_key_that_never_deletes_marks(db_file: Path) -> None:
    """刪 PDF 前程式要把兩欄一起清掉;漏清時資料庫擋下,而不是連帶刪掉頁次或留下半組。"""
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        _mark(conn, moved_pdf_page=4, moved_document_id=2)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM items WHERE id = 2")
        assert conn.execute("SELECT moved_pdf_page, moved_document_id FROM page_marks").fetchall() == [(4, 2)]


def test_a_range_needs_a_positive_repeat_count(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed(conn)
        for value in (0, None):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO recording_doc_ranges (recording_id, document_id, from_ms, cue_text, cue_repeats)"
                    " VALUES (1, 2, 9, '句', ?)",
                    (value,),
                )


def test_downgrade_to_0005(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    command.downgrade(alembic_config(), "0005")
    assert not NEW_TABLES & _tables(db_file)
    with closing(_connect(db_file)) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(pdf_documents)")}
    assert "page_offset" in columns and "page_offset_check" not in columns
