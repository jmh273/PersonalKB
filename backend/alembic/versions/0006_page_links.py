"""page links: recording_docs, recording_doc_ranges, page_marks, recording_parses

Revision ID: 0006
Revises: 0005
Create Date: 2000-01-06 00:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _item_fk(name: str, *, primary_key: bool = False, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.Integer(),
        sa.ForeignKey("items.id", ondelete="CASCADE"),
        primary_key=primary_key,
        nullable=nullable,
    )


def upgrade() -> None:
    # 只新增四個表與一個有預設值的欄位;不讀檔、不補列、不動既有列。
    op.create_table(
        "recording_docs",
        _item_fk("recording_id", primary_key=True),
        _item_fk("document_id", primary_key=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
    )
    op.create_table(
        "recording_doc_ranges",
        sa.Column("id", sa.Integer(), primary_key=True),
        _item_fk("recording_id"),
        _item_fk("document_id"),
        sa.Column("from_ms", sa.Integer(), nullable=False),
        sa.Column("cue_text", sa.Text(), nullable=False),
        sa.Column("cue_index", sa.Integer(), nullable=True),
        sa.Column("cue_repeats", sa.Integer(), nullable=False),
        sa.Column("check_reason", sa.String(length=20), nullable=True),
        sa.CheckConstraint("cue_repeats >= 1", name="ck_recording_doc_ranges_cue_repeats"),
        sa.UniqueConstraint("recording_id", "from_ms", name="uq_recording_doc_ranges_from"),
    )
    op.create_table(
        "page_marks",
        sa.Column("id", sa.Integer(), primary_key=True),
        _item_fk("recording_id"),
        sa.Column("origin", sa.String(length=10), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("cue_text", sa.Text(), nullable=False),
        sa.Column("cue_index", sa.Integer(), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("spoken_page", sa.Integer(), nullable=True),
        _item_fk("document_id", nullable=True),
        sa.Column("pdf_page", sa.Integer(), nullable=True),
        sa.Column("moved_pdf_page", sa.Integer(), nullable=True),
        # 刻意不設 ondelete:兩欄要一起清(程式負責),漏清時刪除 PDF 會被擋下
        sa.Column("moved_document_id", sa.Integer(), sa.ForeignKey("items.id"), nullable=True),
        sa.Column("cue_repeats", sa.Integer(), nullable=False),
        sa.Column("check_reason", sa.String(length=20), nullable=True),
        sa.CheckConstraint("origin IN ('auto', 'manual')", name="ck_page_marks_origin"),
        sa.CheckConstraint("cue_repeats >= 1", name="ck_page_marks_cue_repeats"),
        sa.CheckConstraint("state IN ('active', 'deleted', 'detached')", name="ck_page_marks_state"),
        sa.CheckConstraint(
            "check_reason IS NULL OR check_reason IN ('corrected', 'cue_changed', 'cue_missing', 'doc_changed')",
            name="ck_page_marks_check_reason",
        ),
        sa.CheckConstraint("pdf_page IS NULL OR document_id IS NOT NULL", name="ck_page_marks_page_has_document"),
        sa.CheckConstraint("origin != 'manual' OR pdf_page IS NOT NULL", name="ck_page_marks_manual_page"),
        sa.CheckConstraint("origin != 'auto' OR spoken_page IS NOT NULL", name="ck_page_marks_auto_spoken"),
        sa.CheckConstraint(
            "(moved_pdf_page IS NULL) = (moved_document_id IS NULL)", name="ck_page_marks_moved_pair"
        ),
    )
    op.create_index("ix_page_marks_recording", "page_marks", ["recording_id"])
    op.create_table(
        "recording_parses",
        _item_fk("recording_id", primary_key=True),
        sa.Column("srt_sha256", sa.String(length=64), nullable=False),
        sa.Column("rule", sa.String(length=20), nullable=False),
    )
    op.add_column(
        "pdf_documents",
        sa.Column("page_offset_check", sa.Boolean(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("pdf_documents", "page_offset_check")
    op.drop_table("recording_parses")
    op.drop_index("ix_page_marks_recording", "page_marks")
    op.drop_table("page_marks")
    op.drop_table("recording_doc_ranges")
    op.drop_table("recording_docs")
