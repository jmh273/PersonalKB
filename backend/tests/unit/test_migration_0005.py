"""0005_pdf_recognition(pdf-ocr D1)在獨立的 SQLite 檔上走一遍,並驗 `Item.pdf` 關聯。"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import select

from alembic import command
from app.config import settings
from app.database import async_session_factory
from app.db_migrations import alembic_config
from app.models import Category, DocPage, Item, PdfDocument

NEW_TABLES = {"pdf_documents", "doc_pages"}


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
        "INSERT INTO items (kind, category_id, title, title_key) VALUES ('document', 1, 't', 't')"
    )


def _document(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO pdf_documents (item_id, file_sha256, page_count, plan_rule) VALUES (1, 'f', 3, 'pdf/3')"
    )


def _page(conn: sqlite3.Connection, page: int, source: str = "ocr", status: str = "pending", rotation: int = 0) -> None:
    conn.execute(
        "INSERT INTO doc_pages (item_id, page, source, status, rotation) VALUES (1, ?, ?, ?, ?)",
        (page, source, status, rotation),
    )


def _count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_upgrade_from_0004_adds_two_tables_and_keeps_old_rows(db_file: Path) -> None:
    command.upgrade(alembic_config(), "0004")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        conn.commit()
    assert not NEW_TABLES & _tables(db_file)
    command.upgrade(alembic_config(), "head")
    assert NEW_TABLES <= _tables(db_file)
    with closing(_connect(db_file)) as conn:
        assert _count(conn, "items") == 1
        assert _count(conn, "pdf_documents") == 0  # 不補列:沒有列的 PDF 是合法狀態


def test_defaults_are_empty_hash_unknown_offset_and_untouched_page(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _document(conn)
        _page(conn, 1)
        assert conn.execute(
            "SELECT content_sha256, page_offset, page_offset_manual FROM pdf_documents"
        ).fetchone() == ("", None, 0)
        assert conn.execute(
            "SELECT text, edited, rotation_manual, printed_page, revision FROM doc_pages"
        ).fetchone() == (None, 0, 0, None, 0)


@pytest.mark.parametrize(
    ("page", "source", "status", "rotation"),
    [(1, "ocr", "pending", 0), (2, "scan", "pending", 0), (2, "ocr", "running", 0), (2, "ocr", "pending", 45)],
    ids=["同一頁兩列", "來源", "狀態", "角度"],
)
def test_unique_and_check_constraints(db_file: Path, page: int, source: str, status: str, rotation: int) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _document(conn)
        _page(conn, 1)
        _page(conn, 3, "text", "done", 270)
        _page(conn, 4, "blank", "rendering", 90)
        _page(conn, 5, "ocr", "failed", 180)
        with pytest.raises(sqlite3.IntegrityError):
            _page(conn, page, source, status, rotation)


def test_deleting_the_item_removes_the_document_and_its_pages(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    with closing(_connect(db_file)) as conn:
        _seed_item(conn)
        _document(conn)
        _page(conn, 1)
        conn.execute("DELETE FROM items WHERE id = 1")
        assert (_count(conn, "pdf_documents"), _count(conn, "doc_pages")) == (0, 0)


def test_downgrade_to_0004_drops_the_two_tables(db_file: Path) -> None:
    command.upgrade(alembic_config(), "head")
    command.downgrade(alembic_config(), "0004")
    assert not NEW_TABLES & _tables(db_file)
    assert "conversations" in _tables(db_file)


async def test_item_pdf_is_loaded_with_the_item_and_orm_delete_cascades(clean_db: None) -> None:
    async with async_session_factory() as db:
        category = Category(name="a", name_key="a")
        db.add(category)
        await db.flush()
        item = Item(kind="document", category_id=category.id, title="t", title_key="t")
        item.pdf = PdfDocument(file_sha256="f", page_count=3, plan_rule="pdf/3")
        db.add(item)
        await db.flush()
        db.add(DocPage(item_id=item.id, pdf_page=2, source="ocr", status="pending"))
        await db.commit()
        item_id = item.id
    async with async_session_factory() as db:
        loaded = await db.get(Item, item_id)
        assert loaded is not None and loaded.pdf is not None and loaded.pdf.page_count == 3
        assert [p.pdf_page for p in (await db.execute(select(DocPage))).scalars()] == [2]
        await db.delete(loaded)
        await db.commit()
        assert (await db.execute(select(PdfDocument))).scalars().all() == []
        assert (await db.execute(select(DocPage))).scalars().all() == []
