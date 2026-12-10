"""錄音組的角色與檔名後綴(純函式、唯一來源)。

後綴規則來自 VoiceTranscribe 的檔名配置;這裡只取「要複製的三個角色」與
「判斷前綴延伸的另一組」需要的身分檔後綴,不 import VoiceTranscribe。
"""

ROLE_AUDIO = "audio"
ROLE_POLISHED_SRT = "polished_srt"
ROLE_POLISHED_TXT = "polished_txt"

ROLE_SUFFIX: dict[str, str] = {
    ROLE_AUDIO: ".audio.mp3",
    ROLE_POLISHED_SRT: ".polished.srt",
    ROLE_POLISHED_TXT: ".polished.txt",
}
ROLES: tuple[str, ...] = (ROLE_AUDIO, ROLE_POLISHED_SRT, ROLE_POLISHED_TXT)

# 文件項目的角色:一筆文件在 item_files 恰有一列,角色決定格式。
# 🔴 MUST NOT 併進 ROLE_SUFFIX:split_role/title_of_file/source_scan 的語意是「錄音角色檔」,
# 併進去會讓來源資料夾裡任何 .pdf/.txt 被當成錄音組的檔(design D2)。
DOC_ROLE_SUFFIX: dict[str, str] = {
    "original_pdf": ".pdf",
    "original_docx": ".docx",
    "original_txt": ".txt",
    "original_md": ".md",
}
DOC_ROLES: tuple[str, ...] = tuple(DOC_ROLE_SUFFIX)
ALL_ROLE_SUFFIX: dict[str, str] = {**ROLE_SUFFIX, **DOC_ROLE_SUFFIX}

# 判斷「X.polished.txt 其實是前綴 X.polished 的未潤稿 TXT」用:該前綴有這些任一個檔就算自成一組。
EXTENSION_MARKER_SUFFIXES: tuple[str, ...] = (
    ".audio.mp3",
    ".manifest.json",
    ".edit.json",
    ".import.json",
)
MANIFEST_SUFFIX = ".manifest.json"

# VoiceTranscribe 還在處理的跡象。
PART_SUFFIX = ".audio.mp3.part"
TMP_SUFFIX = ".tmp"

# 本專案在知識庫資料夾內使用的暫存後綴(複製中、更新前備份、刪除前改名)。
PKB_TMP_SUFFIX = ".pkb-tmp"
PKB_BAK_SUFFIX = ".pkb-bak"
PKB_DEL_SUFFIX = ".pkb-del"
PKB_SUFFIXES: tuple[str, ...] = (PKB_TMP_SUFFIX, PKB_BAK_SUFFIX, PKB_DEL_SUFFIX)


def split_role(filename: str) -> tuple[str, str] | None:
    """`<前綴>.audio.mp3` 這類檔名 → (前綴, 角色);不是三個角色之一 → None。後綴不分大小寫。"""
    lowered = filename.casefold()
    for role, suffix in ROLE_SUFFIX.items():
        if lowered.endswith(suffix) and len(filename) > len(suffix):
            return filename[: len(filename) - len(suffix)], role
    return None


def role_file_name(title: str, role: str) -> str:
    return title + ROLE_SUFFIX[role]


def title_of_file(filename: str) -> str | None:
    """知識庫資料夾內的檔名 → 它占用的標題(前綴);去掉本專案暫存後綴後再看角色後綴。不是角色檔 → None。"""
    for suffix in PKB_SUFFIXES:
        if filename.casefold().endswith(suffix):
            filename = filename[: len(filename) - len(suffix)]
            break
    found = split_role(filename)
    return found[0] if found else None


def doc_type_of(role: str) -> str | None:
    """文件角色 → 格式('pdf'/'docx'/'txt'/'md');錄音角色或未知 → None。"""
    suffix = DOC_ROLE_SUFFIX.get(role)
    return suffix[1:] if suffix else None


def doc_role_of(doc_type: str) -> str:
    return "original_" + doc_type
