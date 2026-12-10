from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Category(Base):
    """分類:對應知識庫位置下的一個資料夾。name_key 是 casefold 後的名稱(不分大小寫唯一)。"""

    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("name_key", name="uq_categories_name_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Item(Base):
    """知識庫項目。kind 本階段只寫 recording;document 預留給文件匯入。

    檔名不存:由「分類名稱＋標題＋角色後綴」推得。recorded_at 是不帶時區的本地時間。
    """

    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("kind IN ('recording', 'document')", name="ck_items_kind"),
        UniqueConstraint("category_id", "title_key", name="uq_items_category_title_key"),
        UniqueConstraint("source_key", name="uq_items_source_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(200))
    title_key: Mapped[str] = mapped_column(String(200))
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    recorded_at_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    timed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    source_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_prefix: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_changed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    files: Mapped[list["ItemFile"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", lazy="selectin"
    )


class ItemFile(Base):
    """項目的一個角色檔(audio / polished_srt / polished_txt)。sha256 是匯入或更新當下複製的那份位元組的雜湊。"""

    __tablename__ = "item_files"
    __table_args__ = (UniqueConstraint("item_id", "role", name="uq_item_files_item_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))

    item: Mapped[Item] = relationship(back_populates="files")
