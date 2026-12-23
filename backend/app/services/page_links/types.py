"""頁次連結的純資料(design D2):資料表的列在純函式裡的樣子。"""

from dataclasses import dataclass

ORIGIN_AUTO = "auto"
ORIGIN_MANUAL = "manual"
STATE_ACTIVE = "active"
STATE_DELETED = "deleted"  # 使用者刪除;重新解析後不可復活
STATE_DETACHED = "detached"  # 所屬 PDF 被解除;不可轉到別份
CHECK_CORRECTED = "corrected"
CHECK_CUE_CHANGED = "cue_changed"
CHECK_CUE_MISSING = "cue_missing"
CHECK_DOC_CHANGED = "doc_changed"


@dataclass
class Mark:
    id: int | None  # None = 還沒寫進資料庫
    origin: str
    state: str
    start_ms: int
    cue_text: str
    cue_index: int | None
    seq: int
    spoken_page: int | None
    document_id: int | None = None  # None = 依分界或主講義
    pdf_page: int | None = None  # None = 由講出的頁碼換算
    moved_pdf_page: int | None = None  # 更新 PDF 時由頁面配對得到
    moved_document_id: int | None = None  # 上面那一頁屬於哪一份;兩者同時有值或同時沒有
    check_reason: str | None = None
    cue_repeats: int = 1  # 上次對照或新增時,相同的比對文字在整份逐字稿出現幾次

    @property
    def user_modified(self) -> bool:
        return (
            self.origin == ORIGIN_MANUAL
            or self.pdf_page is not None
            or self.document_id is not None
            or self.state == STATE_DELETED
        )


@dataclass
class Range:
    id: int | None
    document_id: int
    from_ms: int
    cue_text: str
    check_reason: str | None = None
    cue_repeats: int = 1
    cue_index: int | None = None  # 找不到句子時為 None


@dataclass(frozen=True)
class Sentence:
    cue_index: int
    start_ms: int
    text: str
    pages: tuple[int, ...]  # 這一句講到的頁碼,依句內先後
    corrected: bool = False


@dataclass(frozen=True)
class DocPages:
    offset: int | None  # pdf_page − 印刷頁碼;None = 未知(換算時當 0,但不是 0)
    page_count: int
