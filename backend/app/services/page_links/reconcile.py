"""逐字稿或抽取規則改變後,把舊的頁次與分界對回新的句子(design D6):純函式。

順序:1 文字唯一(舊的 `cue_repeats` 也要是 1)→ 2 文字重複 → 3 句子改了字(時間 ≤ 1 秒)→ 4 對不上 → 5 沒被認領的新結果。
原本就找不到句子的列(`cue_index` 為 NULL)排在仍有句子的列之後認領,不算進第 2 步的次數。
「認領」是 `(句子, 頁碼)`:一個講到的頁碼只能屬於一筆自動頁次,刪除過的照樣認領,所以不會復活。
時間差一律先加上附近以唯一文字對上的那一筆的平移量。
"""

import unicodedata
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from app.services.page_links.types import (
    CHECK_CORRECTED,
    CHECK_CUE_CHANGED,
    CHECK_CUE_MISSING,
    ORIGIN_AUTO,
    STATE_ACTIVE,
    Mark,
    Range,
    Sentence,
)

NEAR_MS = 1000  # 實測相鄰句開始時間差的第 1 百分位是 1.25 秒
SHORT_CHARS = 6  # 短於它的手動頁次與分界,光靠文字相同不算數

Place = Callable[[Mark], tuple[int, int]]  # 這筆現在是(哪一份, PDF 第幾頁)


def match_text(text: str) -> str:
    """NFKC 後去掉空白與標點。"""
    normalized = unicodedata.normalize("NFKC", text)
    return "".join(c for c in normalized if not c.isspace() and unicodedata.category(c)[0] != "P")


def repeats(text: str, texts: Sequence[str]) -> int:
    """`text` 的比對文字在 `texts` 裡出現幾次;至少 1。"""
    wanted = match_text(text)
    return max(1, sum(match_text(other) == wanted for other in texts))


@dataclass
class _Row:
    item: Mark | Range
    text: str
    start: int
    missing: bool = False  # 對照前就找不到句子
    found: Sentence | None = None
    dropped: bool = False  # 規則改版後不再抽到這一頁的、沒動過的自動頁次

    @property
    def auto(self) -> Mark | None:
        item = self.item
        return item if isinstance(item, Mark) and item.origin == ORIGIN_AUTO else None

    @property
    def modified(self) -> bool:
        return not isinstance(self.item, Mark) or self.item.user_modified


class _Matcher:
    def __init__(self, items: Sequence[Mark | Range], sentences: Sequence[Sentence]) -> None:
        self.rows = [
            _Row(
                replace(i),
                match_text(i.cue_text),
                i.start_ms if isinstance(i, Mark) else i.from_ms,
                missing=i.cue_index is None,
            )
            for i in items
        ]
        # 使用者動過的先挑句子
        self.rows.sort(key=lambda row: (not row.modified, row.start))
        self.sentences = sorted(sentences, key=lambda s: s.cue_index)
        self.by_text: defaultdict[str, list[Sentence]] = defaultdict(list)
        for sentence in self.sentences:
            self.by_text[match_text(sentence.text)].append(sentence)
        self.claimed: set[tuple[int, int]] = set()
        self.anchors: list[tuple[int, int]] = []  # (舊時間, 平移量)

    def shifted(self, start: int) -> int:
        if not self.anchors:
            return start
        return max(0, start + min(self.anchors, key=lambda a: abs(a[0] - start))[1])

    def distance(self, row: _Row, sentence: Sentence) -> int:
        return abs(sentence.start_ms - self.shifted(row.start))

    def free(self, row: _Row, sentence: Sentence) -> bool:
        mark = row.auto
        return mark is None or (sentence.cue_index, mark.spoken_page or 0) not in self.claimed

    def take(self, row: _Row, sentence: Sentence) -> None:
        row.found = sentence
        mark = row.auto
        if mark is not None and mark.spoken_page in sentence.pages:
            assert mark.spoken_page is not None
            self.claimed.add((sentence.cue_index, mark.spoken_page))
            mark.seq = sentence.pages.index(mark.spoken_page)

    def take_nearest(self, row: _Row, candidates: Sequence[Sentence]) -> None:
        near = [s for s in candidates if self.free(row, s) and self.distance(row, s) <= NEAR_MS]
        if near:
            self.take(row, min(near, key=lambda s: self.distance(row, s)))

    # --- 1:文字唯一 ---

    def unique(self) -> None:
        short: list[_Row] = []
        anchors: list[tuple[int, int]] = []
        for row in self.rows:
            candidates = self.by_text.get(row.text, [])
            if row.missing or len(candidates) != 1 or row.item.cue_repeats > 1:
                continue  # 原本重複、現在只剩一句:剩下的不一定是原來那一句,交給時間規則
            if row.auto is None and len(row.text) < SHORT_CHARS:
                short.append(row)
            elif self.free(row, candidates[0]):
                self.take(row, candidates[0])
                anchors.append((row.start, candidates[0].start_ms - row.start))
        self.anchors = anchors
        for row in short:
            self.take_nearest(row, self.by_text[row.text])

    # --- 2:文字重複 ---

    def repeated(self) -> None:
        groups: defaultdict[tuple[str, int], list[_Row]] = defaultdict(list)
        others: list[_Row] = []
        for row in self.rows:
            count = len(self.by_text.get(row.text, []))
            if row.missing or count == 0 or (count == 1 and row.item.cue_repeats == 1):
                continue
            mark = row.auto
            if mark is None:
                others.append(row)
            else:
                groups[(row.text, mark.spoken_page or 0)].append(row)
        for (text, page), rows in groups.items():
            mentioning = [s for s in self.by_text[text] if page in s.pages]
            if len(self.by_text[text]) > 1 and len(rows) == len(mentioning):  # 次數相同:依先後一一對上,整份平移也不影響
                for row, sentence in zip(sorted(rows, key=lambda r: r.start), mentioning, strict=True):
                    self.take(row, sentence)
                continue
            for row in rows:
                self.take_nearest(row, mentioning or self.by_text[text])
        for row in others:
            self.take_nearest(row, self.by_text[row.text])

    def recover(self) -> None:
        """原本就找不到句子的列:仍有句子的列認領完,才認領剩下的。

        原本唯一、現在也唯一的直接對回(整份平移也算);其餘只認時間相近的。
        """
        for row in self.rows:
            if not row.missing:
                continue
            candidates = self.by_text.get(row.text, [])
            only = len(candidates) == 1 and row.item.cue_repeats == 1
            if only and not (row.auto is None and len(row.text) < SHORT_CHARS):
                if self.free(row, candidates[0]):
                    self.take(row, candidates[0])
            else:
                self.take_nearest(row, candidates)

    # --- 抽取規則改版 ---

    def unmentioned(self) -> list[tuple[_Row, Sentence]]:
        """文字對上、但該句不再抽到這一頁:沒動過的移除,回傳使用者改過、要照第 3 步保留的。

        只在規則改版時呼叫:規則沒變時文字相同、抽取結果就相同,重做會把已確認過的又標一次。
        """
        kept: list[tuple[_Row, Sentence]] = []
        for row in self.rows:
            mark = row.auto
            if mark is None or row.found is None or mark.state != STATE_ACTIVE:
                continue
            if mark.spoken_page in row.found.pages:
                continue
            if mark.user_modified:
                kept.append((row, row.found))
            else:
                row.dropped = True
        return kept

    # --- 3:句子改了字 ---

    def changed(self, place: Place, later: list[tuple[_Row, Sentence]]) -> None:
        exact = {row.found.cue_index for row in self.rows if row.found is not None}
        open_sentences = [s for s in self.sentences if s.cue_index not in exact]
        for row in sorted(self.rows, key=lambda r: r.missing):  # 仍有句子的先
            if row.found is not None:
                continue
            near = [s for s in open_sentences if self.distance(row, s) <= NEAR_MS]
            if not near:
                continue
            sentence = min(near, key=lambda s: self.distance(row, s))
            mark = row.auto
            if mark is None:  # 手動頁次與分界:跟過去
                row.found = sentence
                row.item.check_reason = CHECK_CUE_CHANGED
            elif mark.spoken_page in sentence.pages and self.free(row, sentence):
                self.take(row, sentence)
            elif mark.user_modified and mark.state == STATE_ACTIVE:
                later.append((row, sentence))
        # 「講到同一頁」的先認領完,才輪到改過而頁碼對不上的接手剩下的那一個
        for row, sentence in later:
            self.keep_user_page(row, sentence, place)

    def keep_user_page(self, row: _Row, sentence: Sentence, place: Place) -> None:
        """使用者改過的自動頁次,而該句不再講到原來那一頁:保留使用者的頁,接手該句的新結果。"""
        mark = row.auto
        assert mark is not None
        row.found = sentence
        open_pages = [p for p in sentence.pages if (sentence.cue_index, p) not in self.claimed]
        if not open_pages:
            mark.check_reason = CHECK_CUE_CHANGED
            return
        page = sentence.pages[mark.seq] if mark.seq < len(sentence.pages) else open_pages[0]
        if page not in open_pages:
            page = open_pages[0]
        document_id, pdf_page = place(mark)
        _, new_page = place(replace(mark, spoken_page=page, pdf_page=None, moved_pdf_page=None, moved_document_id=None))
        # 記下新講的頁碼,下一次重新解析才不會把它當成沒被認領的新結果
        mark.document_id, mark.pdf_page, mark.spoken_page = document_id, pdf_page, page
        mark.seq = sentence.pages.index(page)
        self.claimed.add((sentence.cue_index, page))
        if new_page != pdf_page:
            mark.check_reason = CHECK_CUE_CHANGED

    # --- 4、5 ---

    def settle(self, row: _Row) -> Mark | Range | None:
        item, sentence = row.item, row.found
        if row.dropped:
            return None
        if sentence is None:
            if isinstance(item, Mark) and item.state == STATE_ACTIVE and not item.user_modified:
                return None
            start, text = self.shifted(row.start), item.cue_text
            # 原本就沒有句子的不重標:使用者可能已經確認過
            if item.cue_index is not None and (not isinstance(item, Mark) or item.state == STATE_ACTIVE):
                item.check_reason = CHECK_CUE_MISSING
        else:
            start, text = sentence.start_ms, sentence.text
            item.cue_repeats = len(self.by_text[match_text(text)])
            if item.check_reason == CHECK_CUE_MISSING:
                item.check_reason = None
        item.cue_text = text
        item.cue_index = None if sentence is None else sentence.cue_index
        if isinstance(item, Mark):
            item.start_ms = start
        else:
            item.from_ms = start
        return item

    def new_marks(self) -> list[Mark]:
        return [
            Mark(
                None,
                ORIGIN_AUTO,
                STATE_ACTIVE,
                sentence.start_ms,
                sentence.text,
                sentence.cue_index,
                seq,
                page,
                check_reason=CHECK_CORRECTED if sentence.corrected else None,
                cue_repeats=len(self.by_text[match_text(sentence.text)]),
            )
            for sentence in self.sentences
            for seq, page in enumerate(sentence.pages)
            if (sentence.cue_index, page) not in self.claimed
        ]


def reconcile(
    marks: Sequence[Mark],
    ranges: Sequence[Range],
    sentences: Sequence[Sentence],
    place: Place,
    *,
    rule_changed: bool = False,
) -> tuple[list[Mark], list[Range]]:
    """回傳新的一組列(輸入不動);`id` 為 None 的是新的自動頁次,不在結果裡的舊 id 要刪掉。"""
    matcher = _Matcher([*marks, *ranges], sentences)
    matcher.unique()
    matcher.repeated()
    matcher.recover()
    matcher.changed(place, matcher.unmentioned() if rule_changed else [])
    found_marks: list[Mark] = []
    by_time: dict[int, tuple[int, Range]] = {}
    for row in sorted(matcher.rows, key=lambda r: (not r.missing, r.start)):  # 撞在同一時間:有句子的贏
        item = matcher.settle(row)
        if isinstance(item, Mark):
            found_marks.append(item)
        elif item is not None:
            by_time[item.from_ms] = (row.start, item)  # 兩個分界落在同一時間:留原本較後面的
    return [*found_marks, *matcher.new_marks()], [by_time[ms][1] for ms in sorted(by_time)]
