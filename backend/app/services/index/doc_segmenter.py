"""文件的切段(純函式,design D7):`ExtractedDoc` → `SegmentDraft[]`。不碰資料庫與檔案。

🔴 切段器名稱是版本:改任何規則或常數(含 `DOC_TARGET_CHARS`)MUST 把四個名稱的版本加一,
讓既有文件顯示索引過期、需要重切段。

規則:
- 節:PDF 以頁為節;docx/md 以標題為節(標題行是新節的第一個單位);txt 全文一節。段落 MUST NOT 跨節。
  只有標題行的節不產生段落(它的文字已在子節的標題路徑裡)。
- 單位:PDF 與 docx 每個非空行;txt/md 是連續非空行組成的段落(md 標題行單獨一個單位、程式碼區塊整塊一個單位)。
  txt/md 的段落單位超過目標段長 → 改以它的各行為單位。單位字數 = 單位文字 `len`(行以 `\\n` 連接)。
- 累積:從某單位開始依序加入下一個單位,直到字數達到目標或節結束;**下一個單位自己就超過目標時不加入**
  (它自成一段,單位不切斷)。段落文字 = 各單位以 `\\n` 連接。不重疊。
- 位置:PDF `page`;docx/md `heading_path`;所有格式的 `line_from`/`line_to` 是 `ExtractedDoc` 的行號。
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.documents.extract_text import markdown_structure
from app.services.documents.model import DocType, ExtractedDoc, Line
from app.services.index.segmenter import SegmentDraft

# 改規則或常數 MUST 加版本。
# pdf/2:低於門檻的頁在抽取時整頁丟掉。
# pdf/3:抽取改 pdfminer.six(LAParams(all_texts=True))、相容表意字還原、亂碼頁丟掉;
#        升級 pdfminer 或改 LAPARAMS、pdf_text 的門檻與白名單也 MUST 升版本(design D7、D9)。
PDF_SEGMENTER = "pdf/3"
DOCX_SEGMENTER = "docx/1"
TEXT_SEGMENTER = "text/1"
MARKDOWN_SEGMENTER = "markdown/1"

DOC_TARGET_CHARS = 500  # 起點,未量測;與錄音的目標段長同值但各自獨立(改它要升文件切段器版本)

_MD_HEADING_MARKS = re.compile(r"^#{1,6}[ \t]*")


def segmenter_name(doc_type: DocType) -> str:
    """文件類型 → 目前的切段器名稱(呼叫時才讀常數,測試可 monkeypatch)。"""
    return {
        "pdf": PDF_SEGMENTER,
        "docx": DOCX_SEGMENTER,
        "txt": TEXT_SEGMENTER,
        "md": MARKDOWN_SEGMENTER,
    }[doc_type]


@dataclass(frozen=True)
class _Unit:
    text: str
    line_from: int
    line_to: int
    is_heading: bool = False


@dataclass
class _Section:
    page: int | None
    heading_path: list[str] | None
    lines: list[Line]


def _heading_title(doc_type: DocType, text: str) -> str:
    return (_MD_HEADING_MARKS.sub("", text) if doc_type == "md" else text).strip()


def _sections(doc: ExtractedDoc) -> list[_Section]:
    if doc.doc_type == "pdf":
        sections: list[_Section] = []
        for line in doc.lines:
            if not sections or sections[-1].page != line.page:
                sections.append(_Section(line.page, None, []))
            sections[-1].lines.append(line)
        return sections
    if doc.doc_type == "txt":
        return [_Section(None, None, list(doc.lines))] if doc.lines else []
    # docx / md:標題行開新節
    stack: list[tuple[int, str]] = []
    result = [_Section(None, [], [])]
    for line in doc.lines:
        if line.heading_level is not None:
            while stack and stack[-1][0] >= line.heading_level:
                stack.pop()
            stack.append((line.heading_level, _heading_title(doc.doc_type, line.text)))
            result.append(_Section(None, [title for _level, title in stack], []))
        result[-1].lines.append(line)
    return result


def _line_units(lines: Sequence[Line]) -> list[_Unit]:
    return [
        _Unit(line.text.strip(), line.no, line.no, line.heading_level is not None)
        for line in lines
        if line.text.strip()
    ]


def _paragraph_units(lines: Sequence[Line], flags: dict[int, bool], target: int) -> list[_Unit]:
    """txt/md:空行分隔的段落;md 標題行單獨一個單位、程式碼區塊整塊一個單位;超長段落改以各行為單位。"""
    units: list[_Unit] = []
    run: list[Line] = []

    def flush() -> None:
        if not run:
            return
        text = "\n".join(line.text.strip() for line in run)
        if len(text) > target:
            units.extend(_line_units(run))
        else:
            units.append(_Unit(text, run[0].no, run[-1].no))
        run.clear()

    block: list[Line] = []
    for line in lines:
        if flags.get(line.no, False):
            flush()
            block.append(line)
            continue
        if block:
            units.append(_Unit("\n".join(b.text.strip() for b in block), block[0].no, block[-1].no))
            block.clear()
        if line.heading_level is not None:
            flush()
            units.append(_Unit(line.text.strip(), line.no, line.no, True))
        elif line.text.strip():
            run.append(line)
        else:
            flush()
    flush()
    if block:
        units.append(_Unit("\n".join(b.text.strip() for b in block), block[0].no, block[-1].no))
    return units


def _units(doc: ExtractedDoc, section: _Section, code_flags: dict[int, bool], target: int) -> list[_Unit]:
    if doc.doc_type in ("pdf", "docx"):
        return _line_units(section.lines)
    return _paragraph_units(section.lines, code_flags, target)


def _accumulate(units: Sequence[_Unit], target: int) -> list[Sequence[_Unit]]:
    groups: list[Sequence[_Unit]] = []
    start = 0
    while start < len(units):
        end, total = start, len(units[start].text)
        while total < target and end + 1 < len(units) and len(units[end + 1].text) <= target:
            end += 1
            total += len(units[end].text)
        groups.append(units[start : end + 1])
        start = end + 1
    return groups


def segment_document(doc: ExtractedDoc, target_chars: int) -> list[SegmentDraft]:
    code_flags: dict[int, bool] = {}
    if doc.doc_type == "md":
        _levels, in_block = markdown_structure([line.text for line in doc.lines])
        code_flags = {line.no: flag for line, flag in zip(doc.lines, in_block, strict=True)}
    drafts: list[SegmentDraft] = []
    for section in _sections(doc):
        units = _units(doc, section, code_flags, target_chars)
        if all(unit.is_heading for unit in units):
            continue  # 沒有內容,或只有標題行
        for group in _accumulate(units, target_chars):
            drafts.append(
                SegmentDraft(
                    seq=len(drafts),
                    text="\n".join(unit.text for unit in group),
                    page=section.page,
                    heading_path=None if section.heading_path is None else list(section.heading_path),
                    line_from=group[0].line_from,
                    line_to=group[-1].line_to,
                )
            )
    return drafts
