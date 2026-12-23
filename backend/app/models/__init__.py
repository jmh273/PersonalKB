from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.services.library.roles import doc_type_of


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
    # selectin:同步的 `source_fingerprint(item)` 要讀得到 content_sha256
    pdf: Mapped["PdfDocument | None"] = relationship(
        cascade="all, delete-orphan", lazy="selectin", passive_deletes=True
    )

    @property
    def doc_type(self) -> str | None:
        """文件的格式('pdf'/'docx'/'txt'/'md'),由 item_files 的文件角色推得(不存欄位,design D2);錄音為 None。"""
        for file in self.files:
            found = doc_type_of(file.role)
            if found is not None:
                return found
        return None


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


class PdfDocument(Base):
    """一份 PDF 的文件層級資料(pdf-ocr D1)。沒有列的 PDF(升級前匯入)是合法狀態。

    `page_offset` = PDF 頁碼 − 印刷頁碼,NULL = 未知(不是 0);`page_offset_manual` 時自動計算不得覆蓋。
    `content_sha256` 是已存文字的雜湊,沒有已存文字則為空字串。
    """

    __tablename__ = "pdf_documents"

    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    file_sha256: Mapped[str] = mapped_column(String(64))
    page_count: Mapped[int] = mapped_column(Integer)
    plan_rule: Mapped[str] = mapped_column(String(40))
    content_sha256: Mapped[str] = mapped_column(String(64), default="", server_default="")
    page_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_offset_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # 手動位移在更新 PDF 後推不出新值(page-links D7)
    page_offset_check: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class DocPage(Base):
    """PDF 的一頁(pdf-ocr D1)。文字層的頁 `text` 為 NULL;空字串 = 確定沒有文字。

    `pdf_page` 是 PDF 頁碼(1 起,欄名 `page`);`printed_page` 是頁面上印的頁碼。
    `revision` 在每次重設、轉向、修正時加一,讓較舊的辨識結果作廢。
    """

    __tablename__ = "doc_pages"
    __table_args__ = (
        UniqueConstraint("item_id", "page", name="uq_doc_pages_item_page"),
        CheckConstraint("source IN ('text', 'ocr', 'blank')", name="ck_doc_pages_source"),
        CheckConstraint(
            "status IN ('done', 'pending', 'rendering', 'failed')", name="ck_doc_pages_status"
        ),
        CheckConstraint("rotation IN (0, 90, 180, 270)", name="ck_doc_pages_rotation"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    pdf_page: Mapped[int] = mapped_column("page", Integer)
    source: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    rotation: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rotation_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    printed_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class Segment(Base):
    """段落:項目文字切出的連續句子(design D1、D3)。位置欄位一次備齊,未使用的為 NULL。

    錄音用句序(sentence_*,與字幕逐句同序)與時間(start_ms/end_ms);頁碼、標題路徑、行號是階段 4 的預留。
    heading_path 是 JSON 字串陣列。
    """

    __tablename__ = "segments"
    __table_args__ = (
        UniqueConstraint("item_id", "seq", name="uq_segments_item_seq"),
        CheckConstraint("(start_ms IS NULL) = (end_ms IS NULL)", name="ck_segments_time_pair"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    start_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sentence_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sentence_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    heading_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    line_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_to: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ItemIndex(Base):
    """切段做到哪一版、最近一次索引工作的失敗(design D1)。「向量是否最新」不存這裡,每次由向量說明檔算出。"""

    __tablename__ = "item_index"

    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    segmenter: Mapped[str] = mapped_column(String(40))
    source_sha256: Mapped[str] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class AppSetting(Base):
    """設定鍵值;value 是 JSON 文字。鍵:gemini_api_key、text_model、embedding_model、prices、kb_dir。"""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class LlmUsage(Base):
    """每次 Gemini 呼叫(成功或失敗)的用量與費用。cost_usd 為 NULL = 單價不明(不是 0);單價是呼叫當時的快照。"""

    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    purpose: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(200))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    thinking_tokens: Mapped[int] = mapped_column(Integer, default=0)
    price_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_output: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    ok: Mapped[bool] = mapped_column(Boolean)
    error_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    estimated: Mapped[bool] = mapped_column(Boolean, default=False)


class Conversation(Base):
    """問答的一段對話。時間由服務層以 UTC(不帶時區)寫入,API 輸出時再補上時區。"""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)

    turns: Mapped[list["ConversationTurn"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ConversationTurn.seq",
    )


class ConversationTurn(Base):
    """對話的一輪(問題、改寫、回答、範圍快照、費用)。category_ids/category_names 是 JSON 文字,NULL = 全部。"""

    __tablename__ = "conversation_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "seq", name="uq_turns_conversation_seq"),
        CheckConstraint("status IN ('answered', 'not_found', 'blocked')", name="ck_turns_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    standalone_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    rewrite_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    category_ids: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_names: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    excluded_items: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)

    conversation: Mapped[Conversation] = relationship(back_populates="turns")
    sources: Mapped[list["TurnSource"]] = relationship(
        back_populates="turn",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TurnSource.position",
    )


class TurnSource(Base):
    """一輪的出處快照:標題與位置、摘錄都是當時的值;item_id 在項目被刪時由資料庫設為 NULL。"""

    __tablename__ = "turn_sources"
    __table_args__ = (UniqueConstraint("turn_id", "code", name="uq_turn_sources_turn_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    turn_id: Mapped[int] = mapped_column(ForeignKey("conversation_turns.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    code: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[int | None] = mapped_column(
        ForeignKey("items.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200))
    category_name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))
    doc_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    timed: Mapped[bool] = mapped_column(Boolean)
    start_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    heading_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    line_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    excerpt: Mapped[str] = mapped_column(Text)

    turn: Mapped[ConversationTurn] = relationship(back_populates="sources")


class RecordingDoc(Base):
    """錄音連到的 PDF(page-links D2)。`sort_order` 最小者是主講義。"""

    __tablename__ = "recording_docs"

    recording_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    sort_order: Mapped[int] = mapped_column(Integer)


class RecordingDocRange(Base):
    """「這句之後都用這份」的分界。"""

    __tablename__ = "recording_doc_ranges"
    __table_args__ = (
        CheckConstraint("cue_repeats >= 1", name="ck_recording_doc_ranges_cue_repeats"),
        UniqueConstraint("recording_id", "from_ms", name="uq_recording_doc_ranges_from"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    document_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    from_ms: Mapped[int] = mapped_column(Integer)
    cue_text: Mapped[str] = mapped_column(Text)
    cue_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cue_repeats: Mapped[int] = mapped_column(Integer)
    check_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)


class PageMark(Base):
    """一筆頁次(page-links D2)。欄位意義同 `services/page_links/types.Mark`。"""

    __tablename__ = "page_marks"
    __table_args__ = (
        CheckConstraint("origin IN ('auto', 'manual')", name="ck_page_marks_origin"),
        CheckConstraint("cue_repeats >= 1", name="ck_page_marks_cue_repeats"),
        CheckConstraint("state IN ('active', 'deleted', 'detached')", name="ck_page_marks_state"),
        CheckConstraint(
            "check_reason IS NULL OR check_reason IN ('corrected', 'cue_changed', 'cue_missing', 'doc_changed')",
            name="ck_page_marks_check_reason",
        ),
        CheckConstraint("pdf_page IS NULL OR document_id IS NOT NULL", name="ck_page_marks_page_has_document"),
        CheckConstraint("origin != 'manual' OR pdf_page IS NOT NULL", name="ck_page_marks_manual_page"),
        CheckConstraint("origin != 'auto' OR spoken_page IS NOT NULL", name="ck_page_marks_auto_spoken"),
        CheckConstraint(
            "(moved_pdf_page IS NULL) = (moved_document_id IS NULL)", name="ck_page_marks_moved_pair"
        ),
        Index("ix_page_marks_recording", "recording_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    origin: Mapped[str] = mapped_column(String(10))
    state: Mapped[str] = mapped_column(String(10))
    start_ms: Mapped[int] = mapped_column(Integer)
    cue_text: Mapped[str] = mapped_column(Text)
    cue_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cue_repeats: Mapped[int] = mapped_column(Integer)
    seq: Mapped[int] = mapped_column(Integer)
    spoken_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), nullable=True
    )
    pdf_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    moved_pdf_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    moved_document_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), nullable=True)
    check_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)


class RecordingParse(Base):
    """這筆錄音的頁次是由哪一版逐字稿、哪一版規則解析的(page-links D5)。"""

    __tablename__ = "recording_parses"

    recording_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    srt_sha256: Mapped[str] = mapped_column(String(64))
    rule: Mapped[str] = mapped_column(String(20))
