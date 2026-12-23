"""pdf recognition: pdf_documents, doc_pages

Revision ID: 0005
Revises: 0004
Create Date: 2000-01-05 00:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 只新增兩個表,不動既有表、不讀檔、不補列(沒有列的 PDF 是合法狀態)。
    op.create_table(
        "pdf_documents",
        sa.Column(
            "item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("plan_rule", sa.String(length=40), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("page_offset", sa.Integer(), nullable=True),
        sa.Column("page_offset_manual", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.create_table(
        "doc_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("edited", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("rotation", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rotation_manual", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("printed_page", sa.Integer(), nullable=True),
        sa.Column("engine", sa.String(length=100), nullable=True),
        sa.Column("error_code", sa.String(length=30), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("item_id", "page", name="uq_doc_pages_item_page"),
        sa.CheckConstraint("source IN ('text', 'ocr', 'blank')", name="ck_doc_pages_source"),
        sa.CheckConstraint(
            "status IN ('done', 'pending', 'rendering', 'failed')", name="ck_doc_pages_status"
        ),
        sa.CheckConstraint("rotation IN (0, 90, 180, 270)", name="ck_doc_pages_rotation"),
    )


def downgrade() -> None:
    op.drop_table("doc_pages")
    op.drop_table("pdf_documents")
